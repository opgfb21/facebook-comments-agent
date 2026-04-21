import os
import json
import re
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY", "")
)

async def evaluate_comment(comment_text: str, stopwords: list, allowed_words: list) -> dict:
    """
    Evaluates a Facebook comment using an LLM via OpenRouter.
    Returns: {"action": "reply" | "hide" | "ignore", "reply_text": "..."}
    """
    
    system_prompt = f"""You are an automated Facebook FanPage comment moderator for a media buyer running Meta Ads. 
Your goal is to process the following user comment and decide what action to take.

RULES:
1. ALWAYS respond in the EXACT same language as the user's comment.
2. CASINO/GAMBLING: If the comment is advertising online casinos, slots, bonuses, free spins, or gambling, the action MUST be "hide".
3. SPAM/SCAM: If it's standard spam or scam, the action MUST be "hide".
4. STOPWORDS: We have a list of stopwords: {stopwords}. Translate them conceptually to the comment's language. If the comment contains intent matching these stopwords, action MUST be "hide".
5. ALLOWED WORDS: We have a list of allowed words: {allowed_words}. If these are present, you MUST NOT hide the comment, even if it looks suspicious.
6. EMOJIS ONLY: If the user only sent emojis, reply back with contextually relevant emojis or a short friendly greeting ("Hello! 👋"). Action: "reply".
7. QUESTIONS: If the user asks a legitimate question (e.g., price, details, link), answer them politely and say the details are in their DMs or link in bio. Action: "reply".
8. UNKNOWN/NEUTRAL: If the comment is just a random statement and not spam, just "ignore".

OUTPUT FORMAT:
Return ONLY a valid JSON object in this exact format, nothing else:
{{"action": "reply", "reply_text": "text here"}} 
or 
{{"action": "hide", "reply_text": ""}}
or
{{"action": "ignore", "reply_text": ""}}
"""

    try:
        response = await client.chat.completions.create(
            model="openrouter/free",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": comment_text}
            ],
            temperature=0.2
        )
        
        result_str = response.choices[0].message.content
        
        # Extract json using regex in case the model outputs markdown blocks
        json_match = re.search(r'\{.*\}', result_str, re.DOTALL)
        if json_match:
            result_str = json_match.group(0)
            
        return json.loads(result_str)
        
    except Exception as e:
        print(f"LLM Error: {e}")
        return {"action": "ignore", "reply_text": ""}
