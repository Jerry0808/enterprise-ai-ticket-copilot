
import os
from pathlib import Path
from dotenv import load_dotenv
from openai import AzureOpenAI

# 讀取測試專用環境變數
env_path = Path(__file__).parent / ".env.azure-test"
load_dotenv(env_path, override=True)

client = AzureOpenAI(
    azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
    api_key=os.environ["AZURE_OPENAI_API_KEY"],
    api_version="2024-10-21",
    max_retries=0,
    timeout=15.0,
)

# 最小真實模型呼叫
response = client.chat.completions.create(
    model=os.environ["AZURE_OPENAI_DEPLOYMENT"],
    messages=[
        {"role": "user", "content": "Reply only OK."}
    ],
    max_completion_tokens=16,
    temperature=0,
)

print("模型回覆：", response.choices[0].message.content)
print("輸入 Tokens：", response.usage.prompt_tokens)
print("輸出 Tokens：", response.usage.completion_tokens)
print("總 Tokens：", response.usage.total_tokens)
