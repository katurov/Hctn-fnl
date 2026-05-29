import asyncio
from playwright.async_api import async_playwright
import os

async def main():
    async with async_playwright() as p:
        # Path to the persistent profile
        user_data_dir = os.path.abspath("sourcing/zapier/chrome_profile")
        
        # Launch persistent browser
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=False, # Show the browser
            channel="chrome", # Use installed Chrome if available, otherwise Playwright's Chromium
            args=["--no-sandbox"]
        )
        
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://community.zapier.com/how-do-i-3")
        
        print("\n" + "="*50)
        print("Браузер открыт. Пожалуйста, залогиньтесь.")
        print("После того как вы залогинитесь, просто ЗАКРОЙТЕ ОКНО БРАУЗЕРА.")
        print("="*50 + "\n")
        
        # Wait until the browser is closed by the user
        try:
            while True:
                if context.browser:
                    # Check if pages are still open
                    if not context.pages:
                        break
                await asyncio.sleep(1)
        except Exception:
            pass
        
        print("Браузер закрыт. Сохраняю сессию...")
        await context.close()

if __name__ == "__main__":
    asyncio.run(main())
