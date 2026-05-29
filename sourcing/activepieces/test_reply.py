import asyncio
from playwright.async_api import async_playwright
import os

async def main():
    async with async_playwright() as p:
        # Path to the persistent profile
        base_dir = os.path.dirname(os.path.abspath(__file__))
        user_data_dir = os.path.join(base_dir, "chrome_profile")
        
        # Target URL
        url = "https://community.activepieces.com/t/system-slug-change-update/11973"
        screenshot_path = os.path.join(base_dir, "reply_test.png")

        print(f"Запуск браузера для Activepieces...")
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=True, # Headless as requested to run it myself
            channel="chrome",
            args=["--no-sandbox"]
        )
        
        page = context.pages[0] if context.pages else await context.new_page()
        
        print(f"Переход по ссылке: {url}")
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(10) # Wait for Discourse hydration
            
            # Selectors for Discourse reply buttons (same as Make)
            reply_selectors = [
                "button.create.btn-primary", 
                "button.reply.control",
                ".topic-footer-main-buttons button.create"
            ]
            
            reply_btn = None
            for selector in reply_selectors:
                try:
                    reply_btn = await page.wait_for_selector(selector, timeout=10000)
                    if reply_btn and await reply_btn.is_visible():
                        print(f"Найдена кнопка Reply: {selector}")
                        break
                except:
                    continue

            if reply_btn:
                print("Нажатие на кнопку Reply...")
                await reply_btn.scroll_into_view_if_needed()
                await reply_btn.click()
                await asyncio.sleep(5) # Wait for composer to open
                
                print(f"Сохранение скриншота: {screenshot_path}")
                await page.screenshot(path=screenshot_path)
                print("Скриншот успешно сохранен.")
            else:
                print("Кнопка Reply не найдена. Сохранение скриншота страницы для диагностики.")
                await page.screenshot(path=os.path.join(base_dir, "error_debug.png"))

        except Exception as e:
            print(f"Ошибка: {e}")
        finally:
            await context.close()

if __name__ == "__main__":
    asyncio.run(main())
