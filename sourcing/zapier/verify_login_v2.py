import asyncio
from playwright.async_api import async_playwright
import os

async def verify():
    async with async_playwright() as p:
        user_data_dir = os.path.abspath("sourcing/zapier/chrome_profile")
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=True,
            channel="chrome"
        )
        
        # Open a specific thread where we'd expect to see a reply form if logged in
        page = await context.new_page()
        url = "https://community.zapier.com/how-do-i-3/anyone-else-tired-of-the-insightly-export-routine-53401"
        await page.goto(url)
        await asyncio.sleep(5) # Wait for all dynamic content
        
        # Check for reply form which is only visible to logged-in users
        # Based on my research, the reply form has class .js-reply-form or similar
        reply_form = await page.query_selector(".js-reply-form, .qa-reply-form, #reply-form")
        
        # Check for user profile link/avatar
        profile_link = await page.query_selector(".qa-user-profile-link, .avatar, [href*='/members/']")
        
        # Check for absence of "Log in to reply" text
        login_to_reply = await page.query_selector("text='Log in to reply'")
        
        print(f"DEBUG: Reply Form found: {reply_form is not None}")
        print(f"DEBUG: Profile Link found: {profile_link is not None}")
        print(f"DEBUG: 'Log in to reply' text found: {login_to_reply is not None}")
        
        if (reply_form or profile_link) and not login_to_reply:
            print("SUCCESS: Подтверждено. Вы авторизованы в системе.")
        else:
            print("FAILURE: Авторизация не подтверждена.")
            
        await context.close()

if __name__ == "__main__":
    asyncio.run(verify())
