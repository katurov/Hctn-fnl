import os
import json
import logging
from openai import OpenAI
import google.generativeai as genai

logger = logging.getLogger(__name__)

class AIProcessor:
    def __init__(self, openai_key=None, gemini_key=None):
        self.openai_client = OpenAI(api_key=openai_key or os.getenv("OPEN_AI_KEY"))
        genai.configure(api_key=gemini_key or os.getenv("GEMINI_KEY"))
        self.gemini_model = genai.GenerativeModel('gemini-3.1-pro-preview')
        
        self.lib_path = os.path.dirname(__file__)
        self.prompts_path = os.path.join(self.lib_path, "prompts")

    def _load_prompt(self, filename):
        path = os.path.join(self.prompts_path, filename)
        with open(path, 'r', encoding='utf-8') as f:
            return f.read()

    def analyze_task(self, text):
        """Analyzes task text using OpenAI and extracts structured info in English."""
        system_prompt = self._load_prompt("analysis_system.txt")
        user_prompt_template = self._load_prompt("analysis_user.txt")
        user_prompt = user_prompt_template.format(text=text)

        try:
            response = self.openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"}
            )
            return json.loads(response.choices[0].message.content)
        except Exception as e:
            logger.error(f"OpenAI analysis error: {e}")
            return None

    def generate_proposal(self, analysis_data):
        """Generates a commercial proposal using Gemini in the user's original language."""
        prompt_template = self._load_prompt("proposal.txt")
        original_lang = analysis_data.get('original_language', 'English')
        
        prompt = prompt_template.format(
            analysis_json=json.dumps(analysis_data, ensure_ascii=False, indent=2),
            original_lang=original_lang
        )

        try:
            response = self.gemini_model.generate_content(prompt)
            return response.text
        except Exception as e:
            logger.error(f"Gemini proposal generation error: {e}")
            return None
