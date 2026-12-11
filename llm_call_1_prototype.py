import os
import json
import time
from pydantic import BaseModel
from google import genai
from typing import Optional, List
import traceback


class Postprocessing(BaseModel):
    function: str
    input_col: List[str]
    params: str


class QueryPlan(BaseModel):
    tier: str
    sql: Optional[str]
    clarifying_question: Optional[str] = None
    post_processing: List[Postprocessing] = []


def get_client():
    """Initialize Gemini client, raise with clear message if missing."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set in environment")
    return genai.Client(api_key=api_key)


DEFAULT_SYSTEMPROMPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "systemprompt.txt")


def ask(question, systemprompt_path=DEFAULT_SYSTEMPROMPT, sql_error=None, reminder=None):
    try:
        with open(systemprompt_path) as f:
            SYSTEM_PROMPT = f.read()
    except Exception as e:
        print(f"Error reading system prompt: {e}")
        return

    try:
        client = get_client()
    except Exception as e:
        print(f"Error initializing Gemini client: {e}")
        return

    contents = SYSTEM_PROMPT + " \n\nQuestion: " + question
    if sql_error:
        contents += (
            "\n\nThe SQL from your previous attempt failed with this error:\n"
            + sql_error
            + "\nWrite corrected SQL that avoids this error."
        )
    if reminder:
        contents += "\n\n" + reminder

    # Retry on 503 (model overloaded) - transient, not a bug
    max_retries = 3
    response = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=contents,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": QueryPlan
                }
            )
            break
        except Exception as e:
            msg = str(e)
            transient = "503" in msg or "429" in msg or "RESOURCE_EXHAUSTED" in msg
            if transient and attempt < max_retries - 1:
                wait = 2 ** (attempt + 1)
                print(f"Model busy / rate-limited, retrying in {wait}s (attempt {attempt+1}/{max_retries})...")
                time.sleep(wait)
                continue
            print(f"Error from LLM or parsing: {e}")
            traceback.print_exc()
            return

    try:
        plan = QueryPlan.model_validate_json(response.text)
    except Exception as e:
        print(f"Error parsing LLM response: {e}")
        traceback.print_exc()
        return None

    print(plan.tier)
    print(plan.sql)
    print(plan.clarifying_question)
    print(len(plan.post_processing))
    for step in plan.post_processing:
        print(step.function, step.input_col, step.params)
    print("------------------------")
    return plan

