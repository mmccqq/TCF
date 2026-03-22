import asyncio
import json
import re
import time
import random
from pathlib import Path
from playwright.async_api import async_playwright
import asyncio
import json
import random
from pathlib import Path
from datetime import datetime





#!/usr/bin/env python3
"""
TCF Writing Crawler - 最终优化版
延迟策略: 每页12-15秒，每月(20页)休息30-35秒
"""

import asyncio
import json
import random
from pathlib import Path
from datetime import datetime

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    print("请安装: pip install playwright && playwright install")

MONTH_MAP = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4,
    "May": 5, "Jun": 6, "Jul": 7, "Aug": 8,
    "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12
}

class TCFCrawlerFinal:
    def __init__(self, output_dir: str = "."):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.urls = self.parse_url_file("./TCF/questions.txt")
        self.results = {}
        
        # 内置账号信息
        self.email = ""
        self.password = ""
    
    def parse_url_file(self, filepath):
        entries = []
        with open(filepath, encoding="utf-8") as f:
            lines = [l.strip() for l in f if l.strip()]
        i = 0
        while i < len(lines):
            title_line = lines[i]
            meta_line  = lines[i + 1] if i + 1 < len(lines) else ""
            match = re.search(r"Year:\s*(\d+)\s*\|\s*Month:\s*(\w+)\s*\|\s*Set:\s*(\d+)", meta_line)
            if match:
                year      = match.group(1)
                month_str = match.group(2)          # e.g. "Feb"
                month_num = MONTH_MAP.get(month_str)
                set_num   = match.group(3)
                entries.append({
                    "url":       f"https://tcfprep.com/writing/{year}_{month_num}_3_{set_num}",
                    "year":      int(year),
                    "month":     month_str,          # "Feb"
                    "month_num": month_num,          # 2
                    "set":       int(set_num),
                })
                i += 2
            else:
                i += 1
        return entries

    async def auto_login(self, page):
        """自动登录"""
        print("\n🔐 正在自动登录...")
        print(f"账号: {self.email}")
        
        try:
            await page.goto("https://tcfprep.com/login", 
                          wait_until="domcontentloaded", 
                          timeout=60000)
            await asyncio.sleep(2)
            
            # 填写邮箱
            try:
                await page.fill("input[type='email']", self.email)
                print("✓ 已填写邮箱")
            except:
                await page.fill("input[placeholder*='Email']", self.email)
                print("✓ 已填写邮箱")
            
            await asyncio.sleep(0.5)
            
            # 填写密码
            try:
                await page.fill("input[type='password']", self.password)
                print("✓ 已填写密码")
            except:
                await page.fill("input[placeholder*='Password']", self.password)
                print("✓ 已填写密码")
            
            await asyncio.sleep(0.5)
            
            # 点击登录
            try:
                await page.click("button:has-text('LOGIN')")
                print("✓ 已点击登录按钮")
            except:
                try:
                    await page.click("button[type='submit']")
                    print("✓ 已点击登录按钮")
                except:
                    await page.keyboard.press("Enter")
                    print("✓ 已按Enter键")
            
            print("⏳ 等待登录完成...")
            await asyncio.sleep(5)
            
            current_url = page.url
            if "login" not in current_url.lower():
                print("✓ 登录成功!")
                return True
            else:
                await asyncio.sleep(3)
                current_url = page.url
                if "login" not in current_url.lower():
                    print("✓ 登录成功!")
                    return True
                else:
                    print("✗ 登录失败")
                    return False
            
        except Exception as e:
            print(f"✗ 登录出错: {e}")
            return False

    async def save_cookies(self, context):
        """保存cookies"""
        try:
            cookies = await context.cookies()
            cookies_path = self.output_dir / "tcf_cookies.json"
            with open(cookies_path, "w", encoding="utf-8") as f:
                json.dump(cookies, f, ensure_ascii=False, indent=2)
            print(f"✓ 已保存 {len(cookies)} 个cookies")
            return True
        except Exception as e:
            print(f"✗ 保存cookies失败: {e}")
            return False

    def load_cookies(self):
        """加载cookies"""
        cookies_path = self.output_dir / "tcf_cookies.json"
        if not cookies_path.exists():
            return None
        try:
            with open(cookies_path, "r") as f:
                return json.load(f)
        except:
            return None

    async def crawl_page(self, page, url_info):
        """爬取单个页面"""
        url = url_info["url"]
        
        try:
            await page.goto(url, wait_until="load", timeout=60000)
            
            # 随机等待 12-15秒
            wait_time = random.uniform(12, 15)
            await asyncio.sleep(wait_time)
            
            content = await page.text_content("body")
            title = await page.title()
            
            if "|" in title:
                title = title.split("|")[0].strip()
            
            # 检查登录
            if "Sign in" in content and "Email *" in content:
                return None
            
            # 检查不可用
            if "not available" in content.lower() or "oops" in content.lower():
                return None
            
            # 检查内容
            has_content = any(keyword in content for keyword in [
                "Document 1", "Document 2", "Task 3", 
                "Compare opinions", "your point of view",
                "Le Bien", "La Technologie", "L'Éducation",
                "Document 1:", "Document 2:"
            ])
            
            if not has_content:
                return None
            
            result = {
                "title": title,
                "content": content,
                "url": url,
                "timestamp": datetime.now().isoformat(),
                **url_info
            }
            
            self.results[url] = result
            return result
            
        except Exception as e:
            return None

    async def run(self, headless=True, max_pages=None, force_login=False):
        """运行爬虫"""
        urls_to_crawl = self.urls[:max_pages] if max_pages else self.urls
        
        # 计算预估时间
        estimated_time = len(urls_to_crawl) * 13.5  # 平均每页13.5秒
        num_months = (len(urls_to_crawl) + 19) // 20  # 向上取整
        rest_time = (num_months - 1) * 32.5  # 平均每月休息32.5秒
        total_seconds = estimated_time + rest_time
        total_minutes = total_seconds / 60
        
        print(f"\n{'='*60}")
        print("TCF Writing Crawler - 最终优化版")
        print(f"{'='*60}")
        print(f"总页面: {len(urls_to_crawl)}")
        print(f"延迟策略: 每页 12-15秒 | 每月(20页)休息 30-35秒")
        print(f"预估时间: {total_minutes:.1f} 分钟 (约 {total_minutes/60:.1f} 小时)")
        print(f"{'='*60}\n")
        
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=headless,
                args=["--disable-blink-features=AutomationControlled"]
            )
            
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                viewport={'width': 1920, 'height': 1080}
            )
            
            page = await context.new_page()
            
            # 登录处理
            if not force_login:
                cookies = self.load_cookies()
                if cookies:
                    print(f"✓ 加载了 {len(cookies)} 个已保存的cookies")
                    await context.add_cookies(cookies)
                else:
                    force_login = True
            
            if force_login or not cookies:
                login_success = await self.auto_login(page)
                if not login_success:
                    print("\n✗ 登录失败，无法继续")
                    await page.close()
                    await context.close()
                    await browser.close()
                    return
                await self.save_cookies(context)
                await asyncio.sleep(2)
            
            # 开始爬取
            print(f"\n{'='*60}")
            print("开始爬取")
            print(f"{'='*60}\n")
            
            start_time = datetime.now()
            success = 0
            last_month = None
            
            for i, url_info in enumerate(urls_to_crawl, 1):
                month = url_info['month']
                month_num = url_info['month_num']
                set_num = url_info['set']
                
                # 检测是否换月了
                if last_month is not None and last_month != month_num and i > 1:
                    rest_time = random.uniform(30, 35)
                    print(f"\n{'─'*60}")
                    print(f"💤 完成 {last_month}月，休息 {rest_time:.1f}秒...")
                    print(f"{'─'*60}\n")
                    await asyncio.sleep(rest_time)
                
                last_month = month_num
                
                print(f"[{i:3d}/{len(urls_to_crawl)}] {month} Set {set_num:2d}", end=" ")
                
                result = await self.crawl_page(page, url_info)
                
                if result:
                    print("✓")
                    success += 1
                else:
                    print("✗")
                
                # 每10个显示详细进度
                if i % 10 == 0:
                    elapsed = (datetime.now() - start_time).total_seconds()
                    avg_time = elapsed / i
                    remaining = (len(urls_to_crawl) - i) * avg_time
                    
                    print(f"           进度: {success}/{i} ({success/i*100:.1f}%)")
                    print(f"           已用: {elapsed/60:.1f}分钟 | 预计剩余: {remaining/60:.1f}分钟\n")
            
            await page.close()
            await context.close()
            await browser.close()
        
        # 最终统计
        total_time = (datetime.now() - start_time).total_seconds()
        
        print(f"\n{'='*60}")
        print(f"完成!")
        print(f"{'='*60}")
        print(f"成功: {success}/{len(urls_to_crawl)} ({success/len(urls_to_crawl)*100:.1f}%)")
        print(f"总耗时: {total_time/60:.1f} 分钟")
        print(f"平均每页: {total_time/len(urls_to_crawl):.1f} 秒")
        print(f"{'='*60}\n")
        
        if self.results:
            self.save_results()
        else:
            print("⚠ 没有成功爬取任何内容")

    def save_results(self):
        """保存结果"""
        # JSON
        json_path = self.output_dir / "tcf_results.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(self.results, f, ensure_ascii=False, indent=2)
        print(f"✓ JSON: {json_path}")
        
        # Markdown
        md_path = self.output_dir / "tcf_results.md"
        sorted_results = sorted(
            self.results.values(),
            key=lambda x: (x["year"], x["month_num"], x["set"]),
            reverse=True
        )
        
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("# TCF Writing Task 3 - 2024\n\n")
            f.write(f"爬取时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
            f.write(f"成功数量: {len(sorted_results)}\n\n")
            
            current_month = None
            for r in sorted_results:
                month_key = f"{r['year']} {r['month']}"
                if month_key != current_month:
                    current_month = month_key
                    f.write(f"\n## {current_month}\n\n")
                
                f.write(f"### Set {r['set']}: {r['title']}\n")
                f.write(f"URL: {r['url']}\n\n")
                
                content = r['content']
                
                if 'Document 1' in content:
                    start = content.find('Document 1')
                    end = len(content)
                    
                    for marker in ['RETURN TO NAVIGATION', 'BACK', '0:']:
                        pos = content.find(marker, start + 100)
                        if pos > 0:
                            end = min(end, pos)
                    
                    excerpt = content[start:end][:2500]
                    f.write("```\n")
                    f.write(excerpt.strip())
                    f.write("\n```\n\n")
                else:
                    f.write("```\n")
                    f.write(content[:1500])
                    f.write("\n```\n\n")
        
        print(f"✓ Markdown: {md_path}")


async def main():
    if not PLAYWRIGHT_AVAILABLE:
        return
    
    crawler = TCFCrawlerFinal()
    
    print("\n模式:")
    print("1. 自动登录 + 无头爬取 (推荐)")
    print("2. 自动登录 + 有界面爬取")
    print("3. 测试 (3页)")
    print("4. 使用已有cookies爬取")
    
    choice = input("\n选择: ").strip()
    
    if choice == "4":
        headless_choice = input("无头模式? (y/n): ").strip().lower()
        headless = headless_choice == 'y'
        await crawler.run(headless=headless, force_login=False)
    elif choice == "3":
        await crawler.run(headless=False, max_pages=3, force_login=True)
    elif choice == "2":
        await crawler.run(headless=False, force_login=True)
    else:
        await crawler.run(headless=True, force_login=True)


if __name__ == "__main__":
    asyncio.run(main())