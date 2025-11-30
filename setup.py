from setuptools import setup

setup(
    name="ai_project",
    version="0.1.0",
    py_modules=[
        "app",
        "ai_model",
        "databse_operations",
        "view_talk_to_your_data",
        "view_data_generation",
        "view_side_bar"
    ],
    install_requires=[
        # Automatically load dependencies from requirements.txt
    ],
)
