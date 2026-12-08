"""Run browser-use with Google Gemini.

Needs a Gemini API key (free at https://aistudio.google.com/apikey):

    export GEMINI_API_KEY=...
    # or: export GOOGLE_API_KEY=...

    uv run examples/gemini.py

ChatGoogle reads GEMINI_API_KEY (or GOOGLE_API_KEY) from the environment.
"""

import asyncio

from browser_use import Agent, Browser
from browser_use.llm import ChatGoogle

# Start the agent — same API as examples/simple.py, only the LLM differs.
agent = Agent(
    task='Find the top 10 Hacker News posts from the last 24 hours',
    llm=ChatGoogle('gemini-2.5-flash'),
    browser=Browser('chromium'),
)
# Agent(task, llm, browser).run() -> result.final_result().

async def main():
    result = await agent.run()
    print(result.final_result())

if __name__ == '__main__':
    asyncio.run(main())
