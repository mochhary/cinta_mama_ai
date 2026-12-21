import os

from dotenv import load_dotenv
from langfuse import Langfuse

# Membaca environment variable dari .env
load_dotenv()

host = os.getenv("LANGFUSE_HOST", "http://localhost:3000")
if host == "http://langfuse:3000":
    host = "http://localhost:3000"

public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
secret_key = os.getenv("LANGFUSE_SECRET_KEY")
if not public_key or not secret_key:
    print("Atur API key project Langfuse lokal di .env terlebih dahulu.")
else:
    langfuse = Langfuse(public_key=public_key, secret_key=secret_key, host=host)
    if langfuse.auth_check():
        print("Langfuse berhasil terhubung!")
    else:
        print("Langfuse gagal terhubung. Periksa host dan API key project lokal.")
    langfuse.flush()