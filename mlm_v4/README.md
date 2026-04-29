# Renmark Biz — MLM + Wellness Platform

## URLs
| Panel | URL | Login |
|-------|-----|-------|
| 🌐 Website | http://127.0.0.1:5000 | Public |
| 👤 Member Login | http://127.0.0.1:5000/login | Register ya login |
| 🏪 Store Billing | http://127.0.0.1:5000/store/login | Admin ne diya mobile/pass |
| 👑 Admin Panel | http://127.0.0.1:5000/admin | 9999999999 / Admin@123 |

## Kaise chalayein (Mac/Linux)
```bash
cd mlm_final
pip3 install flask
python3 app.py
```

## Windows
```
START_WINDOWS.bat double-click karein
```

## Email OTP Enable karna (optional)
app.py kholein, upar:
- SMTP_USER = "yourname@gmail.com"
- SMTP_PASS = "app password (16 chars)"  
- FROM_EMAIL = "yourname@gmail.com"
- EMAIL_ENABLED = True

Gmail App Password: myaccount.google.com → Security → 2-Step → App Passwords

## Store User Banana
1. Admin login → Users → "New Store User" button
2. Naam, mobile, password, store name bharo
3. Store owner /store/login se login kare

## Store Billing Features
- Customer ko mobile ya Member ID se fetch karein (Enter dabao)
- Gift card balance auto-show hoga (50% max use hoga)
- Products click karke add karein, +/- se quantity change
- Discount field available
- "Generate Bill" → receipt print hogi

## MLM Structure
- Joining: ₹8,000 | Gift Card: ₹50,000
- L1=₹2000, L2-3=₹500, L4-8=₹400, L9-10=₹300
- TDS: 2% | Admin Fee: 5% | Min Withdrawal: ₹500
