import asyncio
from playwright.async_api import async_playwright
import os

async def verify():
    async with async_playwright() as p:
        user_data_dir = os.path.abspath("sourcing/zapier/chrome_profile")
        
        # Launch in headless mode for verification
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=True,
            channel="chrome"
        )
        
        page = await context.new_page()
        await page.goto("https://community.zapier.com/how-do-i-3")
        
        # Wait a bit for JS to execute
        await asyncio.sleep(3)
        
        # Check for login markers
        # 1. Check window.inSidedData via JS
        is_guest = await page.evaluate("() => window.inSidedData ? window.inSidedData.user.isGuest : true")
        username = await page.evaluate("() => window.inSidedData ? window.inSidedData.user.username : 'Unknown'")
        
        print(f"DEBUG: isGuest = {is_guest}")
        print(f"DEBUG: Username = {username}")
        
        # 2. Check for "Log in" button vs profile link
        login_button = await page.query_selector("text='Log in'")
        profile_link = await page.query_selector(".qa-user-profile-link, .avatar, [href*='/members/']")

        if not is_guest and username != "Unknown":
            print(f"SUCCESS: Вы успешно авторизованы как {username}!")
        elif not login_button and profile_link:
            print("SUCCESS: Кнопка входа не найдена, обнаружен профиль пользователя.")
        else:
            print("FAILURE: Сессия не обнаружена. Похоже, вы все еще гость.")
            
        await context.close()

if __name__ == "__main__":
    asyncio.run(verify())
