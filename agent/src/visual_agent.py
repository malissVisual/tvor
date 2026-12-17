# agent/src/visual_agent.py
"""
Vizuální modul pro Vizuálního Crawlera.
Slouží k vizualizaci aktivit agenta (analýza, interakce, zpětná vazba) přímo na macOS.
Kompatibilní s agent/README.md a strukturou server/.
"""

import pyautogui
import time
import os
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont

# Konfigurace vizuálu (může být přepsána v .env)
VISUAL_STYLE = os.getenv("VISUAL_STYLE", "minimalist")  # minimalist, neon, heatmap
COLOR_HIGHLIGHT = os.getenv("COLOR_HIGHLIGHT", "cyan")   # barva rámečku zvýrazněné oblasti
COLOR_TEXT = os.getenv("COLOR_TEXT", "white")             # barva textu zpětné vazby
LOG_POSITION = "bottom-right"  # bottom-right, top-left, center

def visualize_focus_area(x, y, width, height, color=COLOR_HIGHLIGHT, duration=0.5):
    """Zobrazí barevný rámeček kolem prvku (analýza oblasti)."""
    try:
        pyautogui.drawRect(x, y, width, height, color=color)
        time.sleep(duration)
        # Vymazání rámečku (přesun myši přes rámeček pro efekt)
        pyautogui.moveTo(x + width//2, y + height//2, duration=0.1)
    except Exception as e:
        print(f"[Vizuál] Chyba při vykreslení rámečku: {e}")

def execute_interaction_point(x, y, duration=0.5):
    """Simuluje interakci s uživatelem (kliknutí) s vizuálními efekty."""
    print(f"[Bot] Přesouvám myši na: {x}, {y}")
    pyautogui.moveTo(x, y, duration=duration)
    pyautogui.click()
    time.sleep(0.2)

def analyze_text_region(x, y, width, height):
    """Simuluje analýzu textu v oblasti (zobrazení textového řádku)."""
    print(f"[Bot] Analýza textu v oblasti: {x}, {y}, {width}, {height}")
    time.sleep(0.5)

def switch_context_window(window_name):
    """Otevře okno s vizuální indikací (přechodový efekt)."""
    print(f"[Bot] Přepínám kontext na okno: {window_name}")
    time.sleep(1)

# Funkce pro vizuální logy (např. v pravém dolním rohu)
def display_feedback_message(message, duration=1.0):
    """Zobrazí textovou zprávu v pravém dolním rohu (zpětná vazba)."""
    try:
        screen_size = pyautogui.size()
        x, y = screen_size[0] - 200, screen_size[1] - 50

        # Získání screenshotu
        screenshot = pyautogui.screenshot()
        # Vytvoření průhledné vrstvy pro text
        overlay = Image.new('RGBA', screenshot.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        # Zobrazení textu
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 14)
        except:
            font = ImageFont.load_default()

        draw.text((x + 10, y), message, fill=COLOR_TEXT, anchor="lm", font=font)

        # Sloučení screenshotu s textovou vrstvou
        screenshot.paste(overlay, (0, 0), overlay)

        return screenshot
    except Exception as e:
        print(f"[Vizuál] Chyba při zobrazení logu: {e}")

def main_visual_loop():
    """Hlavní smyčka agenta (může být volána z hlavního agenta)."""
    print("🚀 Spouštím Vizuálního Crawlera...")
    print("Najdi si okno, kde chceš testovat (např. YouTube, Finder).")
    print("Bot se pokusí analyzovat prvky a interakčně reagovat.")
    print("Stiskni Ctrl+C pro ukončení.\n")

    try:
        while True:
            print("[Bot] Hledám prvky v okně...")
            time.sleep(2)

            print("[Bot] Analýza oblasti...")
            screen_size = pyautogui.size()
            visualize_focus_area(screen_size[0] - 100, screen_size[1] - 100, 200, 50)

            print("[Bot] Analýza textu...")
            analyze_text_region(screen_size[0] - 100, screen_size[1] - 100, 200, 50)

            print("[Bot] Interakce s prvkem...")
            execute_interaction_point(screen_size[0] - 50, screen_size[1] - 50)

            print("[Bot] Přepínám kontext na nové okno...")
            switch_context_window("Finder")

            time.sleep(3)

    except KeyboardInterrupt:
        print("\n🔴 Ukončování Vizuálního Crawlera...")

if __name__ == "__main__":
    main_visual_loop()
