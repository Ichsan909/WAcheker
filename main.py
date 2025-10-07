import os
import time
import shutil
import random
import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from multiprocessing import Process, cpu_count
from tqdm import tqdm   # 🔥 Progress bar

# === Master Profile (login sekali saja) ===
PROFILE_MASTER = os.path.join(os.getcwd(), "wa_profile_master")

def setup_driver(profile_dir):
    options = Options()
    options.add_argument(f"--user-data-dir={profile_dir}")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-notifications")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    options.add_argument("--start-maximized")

    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=options
    )
    return driver

def clone_profile(master, target):
    if not os.path.exists(target):
        shutil.copytree(master, target)
        time.sleep(1)

def is_logged_in(driver, wait):
    try:
        wait.until(EC.presence_of_element_located((By.XPATH, '//div[@contenteditable="true"]')))
        return True
    except:
        return False

def cek_nomor_wa(driver, wait, nomor):
    """Cek apakah nomor aktif di WhatsApp dengan akurasi maksimal"""
    url = f"https://web.whatsapp.com/send?phone={nomor}&text=Halo"

    for attempt in range(3):
        driver.get(url)
        time.sleep(random.uniform(4, 7))  # biar WA sempat update state

        try:
            batas_waktu = time.time() + 12
            status = None

            while time.time() < batas_waktu:
                page = driver.page_source.lower()

                # 🔴 popup error
                try:
                    popup = driver.find_element(By.XPATH, '//div[contains(@data-animate-modal-popup,"true")]')
                    teks = popup.text.lower()
                    error_keywords = [
                        "phone number shared via url is invalid",
                        "not on whatsapp",
                        "does not exist",
                        "couldn't find",
                        "invite to whatsapp",
                        "nomor telepon yang dibagikan",
                        "tidak ada di whatsapp",
                    ]
                    if any(err in teks for err in error_keywords):
                        status = "Tidak"
                        break
                except:
                    pass

                # ✅ chat box
                try:
                    driver.find_element(By.XPATH, '//div[@contenteditable="true"]')
                    status = "Ya"
                    break
                except:
                    pass

                # ⚠️ service unavailable
                if "service unavailable" in page or "layanan tidak tersedia" in page:
                    print(f"⚠️ {nomor} → Service Unavailable, retry lama...")
                    time.sleep(random.randint(40, 60))
                    break

                time.sleep(1.5)

            if status:
                return status

            with open(f"debug_{nomor}.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)

        except Exception as e:
            print(f"⚠️ Error cek {nomor}: {e}")

        jeda_retry = 5 * (attempt + 1)
        print(f"⏳ Retry {attempt+1} untuk {nomor}, tunggu {jeda_retry}s...")
        time.sleep(jeda_retry)

    return "Tidak"

def cek_nomor(worker_id, sub_df, hasil_file, profile_prefix):
    profile_dir = os.path.join(os.getcwd(), f"{profile_prefix}_{worker_id}")
    clone_profile(PROFILE_MASTER, profile_dir)

    driver = setup_driver(profile_dir)
    wait = WebDriverWait(driver, 20)

    driver.get("https://web.whatsapp.com")
    if not is_logged_in(driver, wait):
        print(f"[Worker {worker_id}] ❌ Belum login, hentikan.")
        driver.quit()
        return
    else:
        print(f"[Worker {worker_id}] ✅ Login siap, mulai cek nomor...")

    # 🔥 Tambah progress bar
    for idx, row in tqdm(sub_df.iterrows(), total=len(sub_df), desc=f"Worker {worker_id}", position=worker_id):
        nama = str(row.get("Owner", "Unknown"))
        nomor = str(row["Phone"]).replace(" ", "").replace("+", "").split(".")[0]

        if not nomor.isdigit():
            print(f"[Worker {worker_id}] ⚠️ Nomor tidak valid: {nomor}")
            continue

        time.sleep(random.uniform(3, 8))  # delay natural

        if idx % 50 == 0 and idx > 0:
            print(f"[Worker {worker_id}] 💤 Istirahat sebentar biar aman...")
            time.sleep(random.randint(20, 40))

        status = cek_nomor_wa(driver, wait, nomor)

        if status == "Ya":
            df_temp = pd.DataFrame([{"Owner": nama, "Phone": nomor}])
            df_temp.to_csv(
                hasil_file,
                mode="a",
                header=not os.path.exists(hasil_file),
                index=False
            )

    driver.quit()

if __name__ == "__main__":
    jumlah = int(input("🔢 Mau cek berapa nomor pertama? "))
    worker = int(input(f"⚡ Mau pakai berapa worker paralel? (max aman: {min(cpu_count(), 3)}) "))

    if worker > 3:
        print("⚠️ Worker dibatasi max 3 untuk menghindari block!")
        worker = 3

    df = pd.read_excel("3.6K Italy Travelling Agencies.xlsx").head(jumlah)

    hasil_file = "contacts_with_whatsapp_only_Italy.csv"
    if os.path.exists(hasil_file):
        os.remove(hasil_file)

    if not os.path.exists(PROFILE_MASTER):
        print("🔑 Pertama kali: buka WA Web untuk scan QR...")
        driver = setup_driver(PROFILE_MASTER)
        driver.get("https://web.whatsapp.com")
        input("👉 Scan QR, lalu tekan ENTER di sini...")
        driver.quit()
        print("✅ Session tersimpan di wa_profile_master, siap dipakai paralel.")

    chunk_size = (len(df) // worker) + 1
    chunks = [df.iloc[i:i + chunk_size] for i in range(0, len(df), chunk_size)]

    jobs = []
    for i, chunk in enumerate(chunks):
        p = Process(target=cek_nomor, args=(i, chunk, hasil_file, "wa_profile_worker"))
        jobs.append(p)
        p.start()

    for p in jobs:
        p.join()

    print(f"🎉 Selesai! Nomor aktif tersimpan realtime di {hasil_file} ✅")
