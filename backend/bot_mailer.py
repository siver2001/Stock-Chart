"""
Zero-Dependency Gmail / Google SMTP OTP Mailer for Bot Password Recovery.
Uses Python stdlib smtplib + SSL (smtp.gmail.com:465) with a Google App Password.
Required Environment Variables (Vercel or local .env):
  - BOT_SMTP_USER: Your Gmail address (e.g. yourname@gmail.com)
  - BOT_SMTP_APP_PASSWORD: 16-char Google App Password (from https://myaccount.google.com/apppasswords)
Optional:
  - BOT_SMTP_HOST (default: smtp.gmail.com)
  - BOT_SMTP_PORT (default: 465)
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Tuple


def get_smtp_config() -> dict:
    user = (os.environ.get("BOT_SMTP_USER") or os.environ.get("GMAIL_USER") or "").strip()
    pwd = (
        os.environ.get("BOT_SMTP_APP_PASSWORD")
        or os.environ.get("GMAIL_APP_PASSWORD")
        or ""
    ).replace(" ", "").strip()
    host = (os.environ.get("BOT_SMTP_HOST") or "smtp.gmail.com").strip()
    port = int(os.environ.get("BOT_SMTP_PORT") or "465")
    return {"user": user, "password": pwd, "host": host, "port": port}


def is_gmail_recovery_configured() -> bool:
    cfg = get_smtp_config()
    return bool(cfg["user"] and cfg["password"])


def send_password_reset_otp_email(to_email: str, otp_code: str, ip_address: str = "") -> Tuple[bool, str]:
    cfg = get_smtp_config()
    if not cfg["user"] or not cfg["password"]:
        return False, "Chưa cấu hình BOT_SMTP_USER và BOT_SMTP_APP_PASSWORD (Google App Password) trên máy chủ."

    msg = EmailMessage()
    msg["Subject"] = f"[VN Stock Pro Bot] Mã PIN khôi phục mật khẩu: {otp_code}"
    msg["From"] = f"VN Stock Pro Bot <{cfg['user']}>"
    msg["To"] = to_email.strip()

    ip_note = f"Địa chỉ IP yêu cầu: {ip_address}" if ip_address else ""
    plain = (
        f"Mã PIN (OTP) đặt lại mật khẩu Bot Trade 2 Chiều của bạn là: {otp_code}\n\n"
        f"Mã có hiệu lực trong 10 phút và chỉ sử dụng 1 lần duy nhất.\n"
        f"{ip_note}\n\n"
        f"Nếu KHÔNG PHẢI bạn yêu cầu, hãy bỏ qua email này — kẻ gian không thể đổi mật khẩu nếu không có mã này."
    )
    import html as _html
    safe_ip_note = _html.escape(ip_note) if ip_note else ""
    safe_otp = _html.escape(str(otp_code))
    html = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 520px; margin: 0 auto; background: #0f141e; color: #e6edf3; padding: 24px; border-radius: 12px; border: 1px solid #262e40;">
      <h2 style="margin: 0 0 8px 0; color: #38bdf8;">🛡 Khôi phục mật khẩu Bot Trade</h2>
      <p style="color: #94a3b8; font-size: 14px; line-height: 1.5;">
        Bạn vừa yêu cầu lấy lại mật khẩu cho khu vực <strong>VN Stock Pro · Bot Trade 2 Chiều</strong>.
      </p>
      <div style="margin: 20px 0; padding: 18px; background: #161c28; border: 1px dashed #38bdf8; border-radius: 10px; text-align: center;">
        <div style="font-size: 12px; color: #94a3b8; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 1px;">Mã PIN xác nhận 6 số</div>
        <div style="font-size: 34px; font-weight: 800; letter-spacing: 8px; color: #34d399; font-family: monospace;">{safe_otp}</div>
      </div>
      <p style="font-size: 13px; color: #cbd5e1; line-height: 1.5;">
        ⏱ Mã có hiệu lực trong <strong>10 phút</strong> và tự hủy sau khi dùng hoặc sau 5 lần nhập sai.<br/>
        🌐 {safe_ip_note}
      </p>
      <hr style="border: none; border-top: 1px solid #262e40; margin: 16px 0;" />
      <p style="font-size: 12px; color: #64748b; margin: 0;">
        Nếu bạn không gửi yêu cầu này, hãy bỏ qua email và kiểm tra mục Nhật ký bảo mật trong Bot Workspace.
      </p>
    </div>
    """
    msg.set_content(plain)
    msg.add_alternative(html, subtype="html")

    try:
        ctx = ssl.create_default_context()
        if cfg["port"] == 465:
            with smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=12, context=ctx) as server:
                server.login(cfg["user"], cfg["password"])
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=12) as server:
                server.starttls(context=ctx)
                server.login(cfg["user"], cfg["password"])
                server.send_message(msg)
        return True, f"Đã gửi mã PIN 6 số về Gmail ({to_email}) thành công!"
    except smtplib.SMTPAuthenticationError:
        return False, "Sai Google App Password (BOT_SMTP_APP_PASSWORD). Hãy kiểm tra lại App Password 16 ký tự từ tài khoản Google."
    except Exception as e:
        return False, f"Không gửi được email qua Gmail SMTP: {e}"
