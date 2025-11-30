from sqlalchemy import Table, MetaData, update, create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.types import Integer, Float, String, Boolean, Date, DateTime
import streamlit as st
import datetime
import pandas as pd


engine = create_engine("postgresql+psycopg2://cvicol:password@localhost:5432/mydb")


def initialize_schema(ddl_script):
    ddl_no_fk = []
    ddl_fk_only = []

    statements = [stmt.strip() for stmt in ddl_script.split(';') if stmt.strip()]

    for stmt in statements:
        if stmt.startswith('ALTER TABLE') and 'FOREIGN KEY' in stmt:
            ddl_fk_only.append(stmt)
        else:
            ddl_no_fk.append(stmt)

    ddl_main_sql = ";\n".join(ddl_no_fk)
    ddl_fk_sql = ";\n".join(ddl_fk_only)

    with engine.connect() as conn:
        # Drop ENUM types
        enum_lookup_query = """
            SELECT t.typname
            FROM pg_type t
            JOIN pg_namespace n ON n.oid = t.typnamespace
            WHERE n.nspname = 'public'
            AND t.typtype = 'e'
        """
        found_enums = conn.execute(text(enum_lookup_query))
        enums_to_drop = [row[0] for row in found_enums]

        if enums_to_drop:
            drop_enum_sql = "; ".join([f"DROP TYPE IF EXISTS {enum} CASCADE" for enum in enums_to_drop])
            conn.execute(text(drop_enum_sql))
            conn.commit()

        # Drop tables
        table_lookup_query = """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            AND table_type = 'BASE TABLE'
        """
        tables_to_drop = [row[0] for row in conn.execute(text(table_lookup_query))]
        if tables_to_drop:
            drop_tables_sql = "; ".join([f"DROP TABLE IF EXISTS {table} CASCADE" for table in tables_to_drop])
            conn.execute(text(drop_tables_sql))
            conn.commit()

        # Execute CREATE statements (tables + types)
        conn.execute(text(ddl_main_sql))
        conn.commit()

        # Add FK constraints
        if ddl_fk_sql:
            conn.execute(text(ddl_fk_sql))
            conn.commit()

        print("Database schema created successfully.")

    return {'engine': engine}


def fetch_db_tables(session_state):
    if session_state.engine is None:
        return []

    query = """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
        AND table_type = 'BASE TABLE'
    """
    with session_state.engine.connect() as conn:
        result = conn.execute(text(query))
        tables = [row[0] for row in result]

    return tables


def preview_table_rows(table_name):
    if st.session_state.engine is None:
        return None

    query = f"SELECT * FROM {table_name} LIMIT 10"
    with st.session_state.engine.connect() as conn:
        result = conn.execute(text(query))
        columns = result.keys()
        data = result.fetchall()

    return pd.DataFrame(data, columns=columns)


def insert_sql_payload(sql_payload, session_state):
    if sql_payload is None:
        print("No model response to insert.")
        return

    if session_state.engine is None:
        return

    try:
        with session_state.engine.connect() as conn:
            conn.execute(text(sql_payload))
            conn.commit()

    except SQLAlchemyError as e:
        print(f"Error inserting data to database: {e}")
        raise e
    except Exception as e:
        print(f"Unexpected error: {e}")
        raise e


def validate_and_update_row(session_state, table_name, row_id, new_values):
    engine = session_state.engine
    if engine is None:
        return False, "Database engine is not initialized."

    inspector = inspect(engine)
    if table_name not in inspector.get_table_names():
        return False, f"Table '{table_name}' does not exist."

    # Column metadata
    column_types = {col["name"]: col["type"] for col in inspector.get_columns(table_name)}

    # Primary key
    primary_key_col = inspector.get_pk_constraint(table_name)["constrained_columns"][0]

    # Verify row exists
    row_exists_query = f"""
        SELECT EXISTS (
            SELECT 1 FROM {table_name} WHERE {primary_key_col} = :row_id
        )
    """
    with engine.connect() as conn:
        exists = conn.execute(text(row_exists_query), {"row_id": row_id}).scalar()
        if not exists:
            return False, f"Row with {primary_key_col}={row_id} does not exist."

    # Validate types
    for col, value in new_values.items():
        if col not in column_types:
            return False, f"Column '{col}' does not exist in table '{table_name}'."

        expected_type = column_types[col]

        try:
            if isinstance(expected_type, Integer):
                int(value)
            elif isinstance(expected_type, Float):
                float(value)
            elif isinstance(expected_type, Boolean):
                if not isinstance(value, (bool, str, int)):
                    raise ValueError()
            elif isinstance(expected_type, Date):
                if not isinstance(value, (datetime.date, str)):
                    raise ValueError()
            elif isinstance(expected_type, DateTime):
                if not isinstance(value, (datetime.datetime, str)):
                    raise ValueError()
            elif isinstance(expected_type, String):
                str(value)
            else:
                str(value)

        except Exception:
            return False, f"Value '{value}' for column '{col}' cannot be cast to {expected_type}"

    # Perform the update
    metadata = MetaData()
    metadata.reflect(bind=engine)
    table_obj = Table(table_name, metadata, autoload_with=engine)

    try:
        with engine.begin() as conn:
            stmt = (
                update(table_obj)
                .where(table_obj.c[primary_key_col] == row_id)
                .values(**new_values)
            )
            conn.execute(stmt)
            return True, "Row updated successfully."
    except SQLAlchemyError as e:
        return False, f"Error updating row: {str(e)}"


def strip_sql_markers(query):
    start_tag = "```sql"
    end_tag = "```"
    clean_query = query.strip()

    if clean_query.startswith(start_tag) and clean_query.endswith(end_tag):
        q = clean_query[len(start_tag):]
        q = q[:-len(end_tag)]
        return q.strip()

    return clean_query


def run_sql_query(query):
    if st.session_state.engine is None:
        return []

    cleaned_query = strip_sql_markers(query)

    with st.session_state.engine.connect() as conn:
        result = conn.execute(text(cleaned_query))
        df = pd.DataFrame(result.fetchall(), columns=result.keys())

    return df
