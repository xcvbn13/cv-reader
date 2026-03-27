import json
import pandas as pd

JOB_TITLES = None

def load_job_titles(path="data/job_titles.csv"):

    global JOB_TITLES

    if JOB_TITLES:
        return JOB_TITLES

    job_df = pd.read_csv(path)
    JOB_TITLES = job_df["job_title"].str.lower().tolist()

    return JOB_TITLES