import hashlib
from psycopg2 import IntegrityError
import streamlit as st
from database_operations import (
    initialize_schema,
    fetch_db_tables,
    preview_table_rows,
    insert_sql_payload,
    validate_and_update_row
)
import io, zipfile


# ============================================================
# UI HELPERS
# ============================================================

def inject_css_file(file_path):
    with open(file_path) as css:
        st.markdown(f"<style>{css.read()}</style>", unsafe_allow_html=True)


def render_prompt_input():
    st.title("Data Generation")
    st.text("Prompt")
    prompt_text = st.text_input("Prompt", placeholder="Enter your prompt...", label_visibility="collapsed")
    return prompt_text


def render_schema_uploader():
    uploaded_schema = st.file_uploader(
        "Upload DDL Schema",
        type=['sql', 'json', 'txt', 'ddl'],
        label_visibility="collapsed"
    )

    if uploaded_schema is not None:
        st.success(f"Uploaded: {uploaded_schema.name}")
        st.session_state.ddl_schema = uploaded_schema.read().decode("utf-8")
        st.markdown("---")
        return st.session_state.ddl_schema

    st.markdown("---")
    return None


def render_model_settings():
    st.subheader("Advanced Parameters")

    col_left, col_right = st.columns([0.7, 0.3])

    with col_left:
        st.text("Temperature")
        temperature_val = st.slider(
            "Temperature", 0.0, 1.0, 0.1, 0.01, label_visibility="collapsed"
        )

    with col_right:
        st.text("Max Tokens")
        max_tokens_val = st.number_input(
            "Max Tokens", min_value=1, value=10000, step=1, label_visibility="collapsed"
        )

    generate_btn = st.button("Generate", type="secondary")

    return temperature_val, max_tokens_val, generate_btn


def render_export_buttons(session_state):
    col_csv, col_zip, _ = st.columns([0.2, 0.2, 0.6])

    # =========================================
    # CSV EXPORT
    # =========================================
    with col_csv:
        export_csv_btn = st.button("Save to CSV", type="secondary", icon=":material/save:", width='stretch')

        if export_csv_btn:
            tables = fetch_db_tables(session_state)
            if not tables:
                st.error("No tables found in the DB.")
                return

            all_dfs = {}
            for t in tables:
                df = preview_table_rows(t)
                if df is not None:
                    all_dfs[t] = df

            output = io.StringIO()
            for t_name, df in all_dfs.items():
                output.write(f"=== TABLE: {t_name} ===\n")
                df.to_csv(output, index=False)
                output.write("\n\n")

            st.download_button(
                "Download CSV",
                output.getvalue().encode("utf-8"),
                "tables.csv",
                mime="text/csv",
                key="download_csv"
            )

    # =========================================
    # ZIP EXPORT
    # =========================================
    with col_zip:
        export_zip_btn = st.button("Save to ZIP", type="secondary", icon=":material/save:", width='stretch')

        if export_zip_btn:
            tables = fetch_db_tables(session_state)
            if not tables:
                st.error("No tables found in the DB.")
                return

            all_dfs = {}
            for t in tables:
                df = preview_table_rows(t)
                if df is not None:
                    all_dfs[t] = df

            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zipf:
                for t_name, df in all_dfs.items():
                    csv_bytes = df.to_csv(index=False).encode("utf-8")
                    zipf.writestr(f"{t_name}.csv", csv_bytes)

            st.download_button(
                "Download ZIP",
                zip_buffer.getvalue(),
                "tables.zip",
                type="secondary"
            )


def render_table_selector(tables):
    st.markdown("---")
    st.subheader("Data Preview")

    col_name, col_select = st.columns([0.7, 0.3])
    table_list = tables if tables else ["NO TABLES FOUND"]

    with col_select:
        selected = st.selectbox(
            "Select Table",
            table_list,
            index=0,
            label_visibility="collapsed",
            key="table_selector"
        )

    return selected


def render_table_preview(df):
    st.dataframe(df, width='stretch', hide_index=True)


def render_edit_form():
    st.text("Specify table name, row ID, and new values.")

    col_text, col_btn = st.columns([0.88, 0.12])

    with col_text:
        edit_prompt = st.text_input(
            "Quick Edit",
            placeholder="example: update users id=3 set name='John'",
            label_visibility="collapsed"
        )

    with col_btn:
        submit_edit = st.button("Submit", type="secondary", icon=":material/send:", width='stretch')

    return edit_prompt if submit_edit else None


# ============================================================
# BACKEND OPERATIONS
# ============================================================

MAX_RETRIES = 3


def safe_data_generation(model, ddl_schema, user_prompt, temperature, max_tokens):
    for attempt in range(MAX_RETRIES):
        st.info(f"Generating data... attempt {attempt + 1}/{MAX_RETRIES}")
        print(f"--- Attempt {attempt + 1} ---")

        response = model.generate_database(
            ddl_schema=ddl_schema,
            prompt=user_prompt,
            temperature=temperature,
            max_output_tokens=max_tokens
        )

        if response is None:
            st.error("Model returned no response.")
            return

        try:
            insert_sql_payload(response, st.session_state)
            st.success("Data successfully generated and added.")
            return

        except IntegrityError as e:
            st.warning(f"Integrity Error: {e.orig}. Retrying...")
            continue

        except Exception as e:
            st.error(f"Unexpected error: {e}")
            print(f"Unexpected error: {e}")
            return

    st.error("Failed after repeated integrity errors.")


# ============================================================
# MAIN PAGE
# ============================================================

def render_data_generation_page(model):
    inject_css_file("styles.css")

    st.set_page_config(layout="wide", page_title="Data Assistant")

    user_prompt = render_prompt_input()
    ddl_schema = render_schema_uploader()

    if "last_schema_hash" not in st.session_state:
        st.session_state.last_schema_hash = None
    if "engine" not in st.session_state:
        st.session_state.engine = None

    # If schema updated → recreate DB
    if ddl_schema:
        current_hash = hashlib.sha256(ddl_schema.encode("utf-8")).hexdigest()

        if current_hash != st.session_state.last_schema_hash:
            try:
                st.session_state.update(initialize_schema(ddl_schema))
                st.session_state.last_schema_hash = current_hash
            except Exception as e:
                st.sidebar.error(f"Failed to create DB: {e}")

    tables = fetch_db_tables(st.session_state)

    temp, max_tokens, generate_clicked = render_model_settings()
    render_export_buttons(st.session_state)

    # GENERATE Data
    if generate_clicked:
        if ddl_schema:
            safe_data_generation(model, ddl_schema, user_prompt, temp, max_tokens)
        else:
            st.warning("Upload schema before generating data.")

    # PREVIEW Data
    selected_table = render_table_selector(tables)
    table_data = preview_table_rows(selected_table)
    render_table_preview(table_data)

    # EDIT Data
    edit_prompt = render_edit_form()
    if edit_prompt:
        extracted = model.extract_important_info_from_edit_prompt(edit_prompt)
        st.info(f"Extracted Info: {extracted}")

        if isinstance(extracted, tuple):
            ok, result = validate_and_update_row(
                st.session_state, extracted[0], extracted[1], extracted[2]
            )

            if ok:
                st.success(result)
            else:
                st.error(result)
