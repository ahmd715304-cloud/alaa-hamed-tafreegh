# -*- coding: utf-8 -*-
"""
دخول الحساب الثاني في تليجرام (مرة واحدة فقط).

يُشغَّل في الطرفية:  python3 login_user.py
- يسأل عن رقم الحساب الثاني، ثم عن الرمز الذي يصله في تليجرام: يكتبه صاحب الحساب بيده.
- في النهاية يطبع «سلسلة الدخول»: تُلصق في أسرار GitHub باسم TG_USER_SESSION ولا تُعطى لأحد.
"""
import os

from pyrogram import Client

api_id = int(os.environ.get("TG_API_ID") or input("TG_API_ID: ").strip())
api_hash = os.environ.get("TG_API_HASH") or input("TG_API_HASH: ").strip()

with Client("login_user", api_id=api_id, api_hash=api_hash, in_memory=True) as c:
    me = c.get_me()
    print("\nتم الدخول بالحساب:", me.first_name, me.phone_number)
    print("\nسلسلة الدخول (سرية، لا تُرسل لأحد):\n")
    print(c.export_session_string())
