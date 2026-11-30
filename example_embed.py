from sentence_transformers import SentenceTransformer, util
from google import genai
import os
model = SentenceTransformer('all-MiniLM-L6-v2')
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
q1 = "What is Bradman's career average?"
q2 = ("bradman's career bowling average")
q3 = "Who has the most Test wickets?"

e1 = model.encode(q1)
e2 = model.encode(q2)
e3 = model.encode(q3)

print(util.cos_sim(e1, e2))  
print(util.cos_sim(e1, e3))  
