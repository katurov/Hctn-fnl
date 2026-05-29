import asyncio
from playwright.async_api import async_playwright
import os

async def main():
    async with async_playwright() as p:
        user_data_dir = os.path.abspath("sourcing/make/chrome_profile")
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=False,
            channel="chrome"
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://community.make.com/t/not-receiving-emails-anymore-from-google-sheets/109586")
        
        print("\n" + "="*50)
        print("Браузер открыт в видимом режиме.")
        print("ПРОВЕРЬТЕ: Вы залогинены? Видите ли вы свой аватар?")
        print("Если видите кнопку 'Log In', значит сессия НЕ сохранилась.")
        print("Нажмите любую клавишу в терминале или подождите 60 секунд.")
        print("="*50 + "\n")
        
        try:
            await asyncio.wait_for(asyncio.sleep(60), timeout=60)
        except:
            pass
            
        await context.close()

if __name__ == "__main__":
    asyncio.run(main())
