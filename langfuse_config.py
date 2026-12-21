from dotenv import load_dotenv
from langfuse import get_client

# Membaca environment variable dari .env
load_dotenv()

# Inisialisasi Langfuse
langfuse = get_client()

# Cek koneksi
if langfuse.auth_check():
    print("Langfuse berhasil terhubung!")
else:
    print("Langfuse gagal terhubung!")