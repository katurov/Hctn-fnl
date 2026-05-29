import asyncio
from playwright.async_api import async_playwright
import os

async def main():
    async with async_playwright() as p:
        # Path to the persistent profile
        base_dir = os.path.dirname(os.path.abspath(__file__))
        user_data_dir = os.path.join(base_dir, "chrome_profile")
        
        # Launch persistent browser
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=False, # Show the browser
            channel="chrome", # Use installed Chrome if available
            args=["--no-sandbox"]
        )
        
        page = context.pages[0] if context.pages else await context.new_page()
        # Activepieces community URL with longer timeout
        print("Переход на https://community.activepieces.com/ ...")
        try:
            await page.goto("https://community.activepieces.com/", wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print(f"Предупреждение: Ошибка при загрузке страницы (возможно, таймаут): {e}")
        
        print("\n" + "="*50)
        print("Браузер открыт (Activepieces Community).")
        print("Пожалуйста, залогиньтесь вручную.")
        print("После того как вы залогинитесь, просто ЗАКРОЙТЕ ОКНО БРАУЗЕРА.")
        print("="*50 + "\n")
        
        # Wait until the browser is closed by the user
        try:
            while True:
                if not context.pages:
                    break
                await asyncio.sleep(1)
        except Exception:
            pass
        
        print("Браузер закрыт. Профиль сохранен в sourcing/activepieces/chrome_profile")
        await context.close()

if __name__ == "__main__":
    asyncio.run(main())
