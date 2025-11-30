import streamlit as st
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt

from database_operations import run_sql_query


def show_talk_to_your_data():
    st.title("Talk to your data")
    st.markdown("---")


def execute_seaborn_code(code, df):
    """
    Runs seaborn/matplotlib code coming from the model.
    """
    local_vars = {
        "pd": pd,
        "sns": sns,
        "plt": plt,
        "df": df
    }

    # Clear previous figure
    plt.clf()

    exec(code, {}, local_vars)

    return plt.gcf()


def view_talk_to_your_data_foo(model):
    st.set_page_config(layout="wide")
    show_talk_to_your_data()

    # Init chat history
    if "messages" not in st.session_state:
        st.session_state.messages = []

    # Display all previous messages
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message["type"] == "TEXT":
                st.write(message["text"])

            elif message["type"] == "DATA":
                st.write(message["text"])
                st.code(message["sql"])
                st.dataframe(message["content"])

            elif message["type"] == "PLOT":
                st.pyplot(message["plot_figure"])

    # Chat input
    prompt = st.chat_input("Ask a question about your data...")

    if not prompt:
        return

    # Save user message
    st.session_state.messages.append({
        "role": "user",
        "type": "TEXT",
        "text": prompt
    })

    # SAFETY CHECK
    safety_categories = model.check_prompt_safety(prompt)
    if safety_categories:
        st.error(f"Your prompt is blocked due to: {safety_categories}")
        return

    # MAIN MODEL CALL
    result_type, description, sql_query, python_code = model.generate_answer(
        st.session_state.ddl_schema,
        prompt,
        st.session_state.messages
    )

    # --- HANDLE DATA RESPONSE ---
    if result_type == 'DATA' and sql_query:
        df = run_sql_query(sql_query)

        st.session_state.messages.append({
            "role": "assistant",
            "type": "DATA",
            "sql": sql_query,
            "content": df,
            "text": description
        })

    # --- HANDLE PLOT RESPONSE ---
    elif result_type == 'PLOT' and sql_query and python_code:
        df = run_sql_query(sql_query)
        fig = execute_seaborn_code(python_code, df)

        st.session_state.messages.append({
            "role": "assistant",
            "type": "PLOT",
            "plot_figure": fig
        })

    # --- FALLBACK ---
    else:
        st.session_state.messages.append({
            "role": "assistant",
            "type": "TEXT",
            "text": description or "Your prompt was not understood."
        })
        st.error(f"Your prompt is not correct: {description}")

    st.rerun()
