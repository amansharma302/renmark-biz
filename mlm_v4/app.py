"""
Renmark Biz — MLM + Wellness Platform v4
Flask + SQLite | Professional English | CMS-enabled
"""
from flask import Flask, render_template, request, session, redirect, url_for, jsonify, send_file
from functools import wraps
import os, random, string, hashlib, sqlite3, datetime, json, csv, io, zipfile

app = Flask(__name__)
app.secret_key = "renmark_biz_2026_secret_v4"
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "renmark.db")

# ─── DB HELPERS ───────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def db_row(sql, p=()):
    with get_db() as c: r = c.execute(sql,p).fetchone(); return dict(r) if r else None
def db_all(sql, p=()):
    with get_db() as c: return [dict(r) for r in c.execute(sql,p).fetchall()]
def db_val(sql, p=()):
    with get_db() as c: r = c.execute(sql,p).fetchone(); return r[0] if r else None
def db_run(sql, p=()):
    with get_db() as c: cur=c.execute(sql,p); c.commit(); return cur.lastrowid

# ─── DYNAMIC CONFIG (from DB) ─────────────────────────────────
def get_config(key, default=None):
    r = db_val("SELECT value FROM site_config WHERE key=?", (key,))
    return r if r is not None else default

def set_config(key, value):
    if db_val("SELECT id FROM site_config WHERE key=?", (key,)):
        db_run("UPDATE site_config SET value=? WHERE key=?", (str(value), key))
    else:
        db_run("INSERT INTO site_config (key, value) VALUES (?,?)", (key, str(value)))

def get_commissions():
    rows = db_all("SELECT level, amount FROM commission_config ORDER BY level")
    inf_rate = float(get_config("infinity_commission_rate", "300"))
    base = {r["level"]: float(r["amount"]) for r in rows} if rows else {1:2000,2:500,3:500}
    # For levels 4+, use infinity rate
    for lvl in range(4, 101):
        base[lvl] = inf_rate
    return base

def get_joining_fee():
    return float(get_config("joining_fee", "8000"))

def get_gift_card_val():
    return float(get_config("gift_card_value", "50000"))

# ─── CONSTANTS ────────────────────────────────────────────────
CARD_MAX_PCT  = 50
TDS_PCT, ADMIN_FEE_PCT = 2, 5
RANKS = {1:5,2:15,3:50,4:200,5:500,6:1500,7:2500,8:5000,9:10000,10:20000}
MEGA_AWARDS = {11:{"name":"Hero Award","joins":30000},12:{"name":"Mega Leader","joins":50000},
               13:{"name":"Super Icon","joins":100000},14:{"name":"Global Legend","joins":150000},
               15:{"name":"Ultimate Legacy","joins":300000}}
# Infinity deduction: levels 4+, every even-numbered joining (4,6,8...) triggers deduction
INFINITY_LEVELS_START = 4
INFINITY_EVEN_DEDUCT_LEVELS = {4:3, 5:4, 6:5, 7:5}  # level: how many even joins deducted

# ─── INIT DB ──────────────────────────────────────────────────
def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS site_config (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT UNIQUE NOT NULL,
        value TEXT NOT NULL,
        updated_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS commission_config (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        level INTEGER UNIQUE NOT NULL,
        amount REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS cms_content (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        section TEXT UNIQUE NOT NULL,
        content TEXT NOT NULL,
        updated_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS notices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        body TEXT,
        type TEXT DEFAULT 'info',
        is_active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        mobile TEXT UNIQUE NOT NULL,
        email TEXT,
        password_hash TEXT NOT NULL,
        sponsor_id INTEGER REFERENCES users(id),
        role TEXT DEFAULT 'member',
        is_admin INTEGER DEFAULT 0,
        package_paid INTEGER DEFAULT 0,
        package_approved INTEGER DEFAULT 0,
        payment_screenshot TEXT,
        payment_txn_id TEXT,
        payment_method TEXT DEFAULT 'qr',
        wallet_balance REAL DEFAULT 0,
        total_earned REAL DEFAULT 0,
        total_withdrawn REAL DEFAULT 0,
        direct_count INTEGER DEFAULT 0,
        total_team INTEGER DEFAULT 0,
        current_rank INTEGER DEFAULT 0,
        bank_account TEXT, bank_ifsc TEXT, bank_name TEXT,
        kyc_doc TEXT, kyc_status TEXT DEFAULT 'pending',
        store_name TEXT,
        cart TEXT DEFAULT '{}',
        infinity_balance REAL DEFAULT 0,
        level_join_counts TEXT DEFAULT '{}',
        last_login TEXT,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS mlm_tree (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        ancestor_id INTEGER NOT NULL REFERENCES users(id),
        level_depth INTEGER NOT NULL,
        UNIQUE(user_id, ancestor_id)
    );
    CREATE TABLE IF NOT EXISTS wallet_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        type TEXT NOT NULL, category TEXT NOT NULL,
        amount REAL NOT NULL, balance_before REAL NOT NULL, balance_after REAL NOT NULL,
        description TEXT, reference_id INTEGER,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS commissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        earner_id INTEGER NOT NULL REFERENCES users(id),
        from_user_id INTEGER NOT NULL REFERENCES users(id),
        level_depth INTEGER NOT NULL, amount REAL NOT NULL,
        status TEXT DEFAULT 'credited',
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS payouts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        payout_amount REAL NOT NULL,
        tds_amount REAL NOT NULL,
        admin_fee REAL NOT NULL,
        net_amount REAL NOT NULL,
        bank_account TEXT, bank_ifsc TEXT, bank_name TEXT,
        status TEXT DEFAULT 'generated',
        generated_by INTEGER REFERENCES users(id),
        generated_at TEXT DEFAULT (datetime('now','localtime')),
        transferred_at TEXT,
        notes TEXT
    );
    CREATE TABLE IF NOT EXISTS kyc_docs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        doc_type TEXT,
        doc_filename TEXT,
        status TEXT DEFAULT 'pending',
        admin_note TEXT,
        submitted_at TEXT DEFAULT (datetime('now','localtime')),
        reviewed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS payment_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        amount REAL NOT NULL,
        method TEXT DEFAULT 'qr',
        screenshot TEXT,
        txn_id TEXT,
        store_user_id INTEGER REFERENCES users(id),
        status TEXT DEFAULT 'pending',
        admin_note TEXT,
        created_at TEXT DEFAULT (datetime('now','localtime')),
        reviewed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS gift_cards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
        card_number TEXT UNIQUE NOT NULL,
        original_value REAL DEFAULT 50000,
        current_balance REAL DEFAULT 50000,
        is_active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, category TEXT DEFAULT 'General',
        description TEXT, price REAL NOT NULL,
        original_price REAL, unit TEXT DEFAULT 'piece',
        stock INTEGER DEFAULT 999, badge TEXT,
        rating REAL DEFAULT 4.5, is_active INTEGER DEFAULT 1,
        image_url TEXT,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_number TEXT UNIQUE NOT NULL,
        user_id INTEGER REFERENCES users(id),
        customer_name TEXT, customer_mobile TEXT, customer_email TEXT,
        shipping_address TEXT,
        subtotal REAL DEFAULT 0, discount REAL DEFAULT 0,
        card_used REAL DEFAULT 0, total_amount REAL DEFAULT 0,
        payment_method TEXT DEFAULT 'cash',
        status TEXT DEFAULT 'pending', notes TEXT,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL REFERENCES orders(id),
        product_id INTEGER NOT NULL REFERENCES products(id),
        product_name TEXT NOT NULL,
        price REAL NOT NULL, qty INTEGER NOT NULL, total REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS bills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_number TEXT UNIQUE NOT NULL,
        store_user_id INTEGER NOT NULL REFERENCES users(id),
        customer_name TEXT, customer_mobile TEXT,
        card_id INTEGER REFERENCES gift_cards(id),
        subtotal REAL DEFAULT 0, discount REAL DEFAULT 0,
        card_used REAL DEFAULT 0, cash_amount REAL DEFAULT 0,
        total_amount REAL DEFAULT 0,
        status TEXT DEFAULT 'paid',
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS bill_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id INTEGER NOT NULL REFERENCES bills(id),
        product_id INTEGER REFERENCES products(id),
        product_name TEXT NOT NULL,
        price REAL NOT NULL, qty INTEGER NOT NULL, total REAL NOT NULL
    );
    CREATE TABLE IF NOT EXISTS card_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id INTEGER NOT NULL REFERENCES gift_cards(id),
        store_user_id INTEGER REFERENCES users(id),
        store_name TEXT, bill_id INTEGER,
        bill_amount REAL NOT NULL, card_used REAL NOT NULL,
        cash_paid REAL NOT NULL, balance_before REAL NOT NULL, balance_after REAL NOT NULL,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS infinity_fund (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        from_user_id INTEGER REFERENCES users(id),
        level_depth INTEGER NOT NULL,
        join_count_at_level INTEGER NOT NULL,
        amount REAL NOT NULL,
        description TEXT,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS offers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        offer_type TEXT DEFAULT 'joining_count',
        target_value INTEGER NOT NULL,
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL,
        reward_description TEXT,
        is_active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS offer_qualifiers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        offer_id INTEGER NOT NULL REFERENCES offers(id),
        user_id INTEGER NOT NULL REFERENCES users(id),
        joins_in_period INTEGER DEFAULT 0,
        qualified INTEGER DEFAULT 0,
        qualified_at TEXT,
        UNIQUE(offer_id, user_id)
    );
    CREATE INDEX IF NOT EXISTS idx_tree_anc ON mlm_tree(ancestor_id);
    CREATE INDEX IF NOT EXISTS idx_comm_earn ON commissions(earner_id);
    CREATE INDEX IF NOT EXISTS idx_bill_store ON bills(store_user_id);
    CREATE INDEX IF NOT EXISTS idx_payout_user ON payouts(user_id);
    """)
    conn.commit()

    # Default commission config - levels 1-3 editable, level 4+ infinity rate
    if db_val("SELECT COUNT(*) FROM commission_config") == 0:
        for lvl, amt in {1:2000,2:500,3:500}.items():
            conn.execute("INSERT INTO commission_config (level,amount) VALUES (?,?)", (lvl, amt))
        # Infinity rate (level 4 onwards, single configurable rate)
        if not db_val("SELECT id FROM site_config WHERE key='infinity_commission_rate'"):
            conn.execute("INSERT INTO site_config (key,value) VALUES ('infinity_commission_rate','300')")
        conn.commit()

    # Default site config
    defaults = [("joining_fee","8000"),("gift_card_value","50000"),
                ("site_name","Renmark Biz"),("site_tagline","High-Impact Wellness Network"),
                ("hero_title","Glass Skin Goals"),("hero_subtitle","98% report instant radiance."),
                ("hero_badge","LIVE TRENDING"),("hero_price","499"),
                ("dham_title","The Dhamakedar Difference"),
                ("dham_subtitle","Traditional Ayurveda meets modern explosive bio-tech. No fillers, just fire."),
                ("banner_title","Earn ₹2000 Per Direct Referral"),
                ("banner_subtitle","10-Level commission structure. Unlimited team. Lifetime income."),
                ("footer_about","Pioneering the future of wellness through Dhamakedar herbal formulations."),
                ("qr_code_url","https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=UPI-RENMARK-BIZ"),
                ("upi_id","renmarkbiz@upi"),
                ("testimonial1_name","Ananya Sharma"),("testimonial1_text","3x hair density in 60 days!"),
                ("testimonial2_name","Priya Mehta"),("testimonial2_text","Glass skin in just 30 days!"),
                ("testimonial3_name","Rahul Gupta"),("testimonial3_text","Best immunity booster ever!"),
                ("why1_title","100% Raw Herbs"),("why1_desc","Direct from the Himalayan foothills."),
                ("why2_title","Lab Certified"),("why2_desc","ISO & HALAL certified purity standards."),
                ("why3_title","High Absorption"),("why3_desc","Nano-tech for 5x faster results."),
                ("why4_title","Safe & Pure"),("why4_desc","No heavy metals or parabens ever."),]
    for k, v in defaults:
        if not db_val("SELECT id FROM site_config WHERE key=?", (k,)):
            conn.execute("INSERT INTO site_config (key,value) VALUES (?,?)", (k, v))
    conn.commit()

    # Admin user
    if not db_val("SELECT id FROM users WHERE mobile='9999999999'"):
        conn.execute("""INSERT INTO users (member_id,name,mobile,password_hash,role,is_admin,package_paid,package_approved,email)
                  VALUES ('100000','Super Admin','9999999999',?,'admin',1,1,1,'admin@renmarkbiz.com')""",
               (hash_pw("Admin@123"),))
        conn.commit()
        print("✅ Admin: 9999999999 / Admin@123")

    # Sample products
    if db_val("SELECT COUNT(*) FROM products") == 0:
        prods = [
            ("Active Hair Stimulant","Hair Care","Redensyl + Anagain + Procapil 5% Serum",649,999,"bottle",100,"Best Seller",4.9,
             "https://lh3.googleusercontent.com/aida-public/AB6AXuCae0xCFj_XUL4LhWcCHKI_F0DDRiM4qsA2yFOBsybmZx5TD9kAlgLvSQHOy7MigUzOELJloPnk_ndIsHhKoA-YFHYqi-k1EIPX4cU3ZZiaiXaxwKYkVGgFEPGuFc0hA19KJknJaJYmBBldO1_5ZYUpzhgaBk1uH3UVjMO0yARRaDgo1nJSkAdGz_grMFPOVoxBx5RW8KFupaZ4hhBGu2y-oQFCk78rfEITkMkjvQTZ0SNSqHAKMrcXRi9iP8pmssIaokNrihVgjHnA"),
            ("Radiant Vitamin C","Skin Vitality","Kakadu Plum & Hyaluronic Acid Night Repair",799,None,"bottle",80,None,4.8,
             "https://lh3.googleusercontent.com/aida-public/AB6AXuDbDDzHvkv97NKBqQ2hpSJwm7i32XrIPETTrPO9fuY7V9CceH3N39IVOGRCdEkK2qA9uPkWBDGQsuBK7c9sHyPDWG2Jl58Pn-MVj8925I4sEtl-L1NA1GwLap6q81BuxuQsDskSXELumCpX7_Qpqa5q83krK9meegXCnKr2CnFpLC6LoYJvUcA5w1DH48Z3zAhOxiV9_j04muvUczP04FQBGCEbooHZ9IN708muf7GZ5YeDS3ZzwnAU6t8cFsTC-F2mk_rnfuF88xj7"),
            ("Shield Immunity+","Immunity Boost","Ashwagandha & Zinc Wellness Effervescent",549,None,"bottle",120,"New Launch",5.0,
             "https://lh3.googleusercontent.com/aida-public/AB6AXuCIVCHExWMELdMDG09RbrfpqB-KtVWkzAgG4eqEoNYdneMZ0cfGNQ-S3qRT1ln1DU11l9EwaEx3HhP8w20grh8qHuY2FGXaLbSyeiD5e2GnsKH8Su3K0h5AIVnYAA7i-7FT185juax0pf8pSpScD7ejQvr-sed-f6T-HkpNWdhY0QIdKmvuhUauOHj__myA-Gfw-LFXNTGidVG7k0HRskb1PQPuJVIZLoDfmLs_7g9PeLmwPkhnmcR4OMfIiNB7GnEpRfNJJ4u_pEE5"),
            ("Onion & Kesar Oil","Hair Care","Promotes 3x hair density in 60 days",499,799,"bottle",60,"Trending",4.7,
             "https://lh3.googleusercontent.com/aida-public/AB6AXuABl84EmuGGOLcTXH8847kWCY2nGE89QhaQ1YeSQOVRtlRcnPCxan_KY1A_3Zfj8JR3wJ6Wo4qtfVg2Fj9-TIXRjj3yoc44Nwz5AdNvWIG4VmxhX3XDQNo7GxLxsyS4jg10W_8wOQttDlsJ-lv7GsLcAJpZ9Qgnt10OHFf9Z3OpnY-bae7UefGk35eRc-iwTUJf7HO6NiK8HGQ-48aJ1LSSMObYuDTNNI_NlxYOjIXalhDSqXaojEs_pTsneZAc_wZkOCxnVYEbZ6xN"),
            ("Aloe Vera Gel","Skin Vitality","Pure 99% Aloe for glass skin glow",349,499,"tube",150,"Popular",4.6,
             "https://lh3.googleusercontent.com/aida-public/AB6AXuB0uD_cx8CmySPYCkaZzWLFhOvwkN92RHw-6BxG-DThW3bBIBYY1-JvZ5DU5K_eSHstchFFnGxYaUMwllx5KDfDkNif38kdodR865ZecqUa6oyghKB2CvOw5KoZ9towTptF92WuPVbKpNyNlCczawIKqK0kitEBcbq66TTZlbX-LLbSiumNf-rumvGZQtRCKVM6TRr3Vg7gcrAyIAYwB-oyOPvtjzG9VzVAB4S4eu_wj0VSM1u7Etep9dWMeDRjVoUtT7EPGrF1_ox5"),
            ("Kesar Glow Serum","Skin Vitality","Saffron brightening + skin radiance boost",899,1299,"bottle",40,"Premium",4.8,
             "https://lh3.googleusercontent.com/aida-public/AB6AXuBo5bbTSqDIF8FFeEq-6CsrV8uMutNYbX--7SuAITbArV6_MWKI-DwScWSWzRNd6kuBp_IfEdHYavmzavAGn3-NOKAB8JHjsUG7mWzwvIbV2tluLl9u6UNp8FdLYIWuMlDVtHbwwST9Tg4T8rKqGcdeYPGEgrFX-ZeY-b6cF8EEoIb5VQWA8sDo_c0JrdMDNtjD2pK-jICikHr_5_O-7uoiDtJXjX5pC9nNsqEZaAKEUs6uXznH9GcOPW5CXjZEW-2AQShHHcM7zOdt"),
            ("Detox Green Tea","Detox Mastery","Himalayan herbs detox blend",299,None,"pack",200,None,4.5,None),
            ("Immunity Kadha","Immunity Boost","Tulsi Giloy Mulethi immunity booster",199,299,"pack",300,"Value",4.4,None),
        ]
        for p in prods:
            conn.execute("INSERT INTO products (name,category,description,price,original_price,unit,stock,badge,rating,image_url) VALUES (?,?,?,?,?,?,?,?,?,?)", p)
        conn.commit()
        print("✅ Sample products added")

    # Default notices
    if db_val("SELECT COUNT(*) FROM notices") == 0:
        conn.execute("INSERT INTO notices (title,body,type) VALUES (?,?,?)",
                     ("Welcome to Renmark Biz!", "Complete your KYC to unlock all features.", "info"))
        conn.commit()
    conn.close()

# ─── HELPERS ──────────────────────────────────────────────────
def hash_pw(pw): return hashlib.sha256(pw.encode()).hexdigest()
def verify_pw(pw, h): return hash_pw(pw) == h

def gen_member_id():
    max_id = db_val("SELECT MAX(CAST(member_id AS INTEGER)) FROM users WHERE member_id GLOB '[0-9]*'") or 100000
    return str(int(max_id) + 1)

def gen_bill_no():
    today = datetime.datetime.now().strftime("%Y%m%d")
    n = (db_val("SELECT COUNT(*) FROM bills WHERE date(created_at)=date('now','localtime')") or 0)+1
    return f"BILL-{today}-{n:04d}"

def gen_order_no():
    today = datetime.datetime.now().strftime("%Y%m%d")
    n = (db_val("SELECT COUNT(*) FROM orders WHERE date(created_at)=date('now','localtime')") or 0)+1
    return f"ORD-{today}-{n:04d}"

def gen_card_no():
    return " ".join("".join(random.choices(string.digits,k=4)) for _ in range(4))

def inr(v):
    try: return f"₹{float(v):,.2f}"
    except: return "₹0.00"

def stars(n):
    try: return "⭐" * int(n) if n else ""
    except: return ""

app.jinja_env.globals.update(
    inr=inr, stars=stars, RANKS=RANKS, MEGA_AWARDS=MEGA_AWARDS,
    enumerate=enumerate, int=int, round=round, len=len, float=float,
    str=str, min=min, max=max, abs=abs, zip=zip, list=list, dict=dict,
    get_config=get_config, get_commissions=get_commissions,
    get_joining_fee=get_joining_fee, get_gift_card_val=get_gift_card_val
)

# ─── AUTH ─────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def dec(*a,**kw):
        if "user_id" not in session: return redirect(url_for("login"))
        return f(*a,**kw)
    return dec

def admin_required(f):
    @wraps(f)
    def dec(*a,**kw):
        if "user_id" not in session or not session.get("is_admin"):
            return redirect(url_for("login"))
        return f(*a,**kw)
    return dec

def store_required(f):
    @wraps(f)
    def dec(*a,**kw):
        if "user_id" not in session: return redirect(url_for("store_login"))
        if session.get("role") not in ("store","admin"): return redirect(url_for("store_login"))
        return f(*a,**kw)
    return dec

def current_user():
    if "user_id" not in session: return None
    return db_row("SELECT * FROM users WHERE id=?", (session["user_id"],))

# ─── MLM CORE ─────────────────────────────────────────────────
def credit_wallet(conn, uid, amount, category, desc, ref_id=None):
    row = conn.execute("SELECT wallet_balance FROM users WHERE id=?", (uid,)).fetchone()
    before = float(row[0]) if row else 0; after = before + amount
    conn.execute("UPDATE users SET wallet_balance=?,total_earned=total_earned+? WHERE id=?", (after,amount,uid))
    conn.execute("INSERT INTO wallet_transactions (user_id,type,category,amount,balance_before,balance_after,description,reference_id) VALUES (?,?,?,?,?,?,?,?)",
                 (uid,'credit',category,amount,before,after,desc,ref_id))

def debit_wallet(conn, uid, amount, category, desc, ref_id=None):
    row = conn.execute("SELECT wallet_balance FROM users WHERE id=?", (uid,)).fetchone()
    before = float(row[0]) if row else 0
    if before < amount: return False
    after = before - amount
    conn.execute("UPDATE users SET wallet_balance=? WHERE id=?", (after,uid))
    conn.execute("INSERT INTO wallet_transactions (user_id,type,category,amount,balance_before,balance_after,description,reference_id) VALUES (?,?,?,?,?,?,?,?)",
                 (uid,'debit',category,amount,before,after,desc,ref_id))
    return True

def build_tree(conn, user_id, sponsor_id):
    rows = conn.execute("SELECT ancestor_id,level_depth FROM mlm_tree WHERE user_id=? AND level_depth<10",(sponsor_id,)).fetchall()
    for row in rows:
        try: conn.execute("INSERT OR IGNORE INTO mlm_tree (user_id,ancestor_id,level_depth) VALUES (?,?,?)",(user_id,row[0],row[1]+1))
        except: pass
    conn.execute("INSERT OR IGNORE INTO mlm_tree (user_id,ancestor_id,level_depth) VALUES (?,?,1)",(user_id,sponsor_id))

def get_infinity_deduct_count(level, join_count_at_level):
    """Returns True if this joining should have commission deducted to infinity fund"""
    if level < 4: return False
    if join_count_at_level < 4: return False
    # From 4th joining onwards, every even number: 4,6,8,10...
    if join_count_at_level % 2 != 0: return False
    return True

def fire_commissions(conn, new_user_id):
    import json as _json
    COMM = get_commissions()
    # Unlimited levels - get ALL ancestors
    ancestors = conn.execute("SELECT ancestor_id,level_depth FROM mlm_tree WHERE user_id=? ORDER BY level_depth",(new_user_id,)).fetchall()
    new_mid = conn.execute("SELECT member_id FROM users WHERE id=?",(new_user_id,)).fetchone()[0]
    for anc in ancestors:
        depth, earner_id = anc[1], anc[0]
        # Check if earner is qualified (package_approved)
        earner = conn.execute("SELECT package_approved, level_join_counts, member_id FROM users WHERE id=?",(earner_id,)).fetchone()
        if not earner or not earner[0]:
            continue  # Skip unqualified uplines - commission skipped (not passed up)
        
        amount = COMM.get(depth, 0)
        if amount <= 0: continue
        
        # Update join count at this level for earner
        try:
            jc = _json.loads(earner[1] or '{}')
        except: jc = {}
        level_key = str(depth)
        jc[level_key] = jc.get(level_key, 0) + 1
        join_count = jc[level_key]
        conn.execute("UPDATE users SET level_join_counts=? WHERE id=?",(
            _json.dumps(jc), earner_id))
        
        # Check infinity fund deduction
        if get_infinity_deduct_count(depth, join_count):
            # Deduct to infinity fund instead of wallet
            conn.execute("INSERT INTO infinity_fund (user_id,from_user_id,level_depth,join_count_at_level,amount,description) VALUES (?,?,?,?,?,?)",
                        (earner_id, new_user_id, depth, join_count, amount,
                         f"Infinity deduction L{depth} join#{join_count} from {new_mid}"))
            conn.execute("UPDATE users SET infinity_balance=infinity_balance+? WHERE id=?",(amount,earner_id))
        else:
            conn.execute("INSERT INTO commissions (earner_id,from_user_id,level_depth,amount) VALUES (?,?,?,?)",(earner_id,new_user_id,depth,amount))
            comm_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            credit_wallet(conn,earner_id,amount,'commission',f"Level {depth} commission from Member {new_mid}",comm_id)

def check_rank(conn, uid):
    row = conn.execute("SELECT direct_count,current_rank FROM users WHERE id=?",(uid,)).fetchone()
    if not row: return
    joins,cur = row[0],row[1]; new_rank=cur
    for star,needed in RANKS.items():
        if joins>=needed: new_rank=star
    if new_rank>cur: conn.execute("UPDATE users SET current_rank=? WHERE id=?",(new_rank,uid))

def activate_member(user_id, payment_method="qr", sponsor_id=None):
    """Called after admin approves payment"""
    conn = get_db()
    try:
        card_no = gen_card_no()
        conn.execute("UPDATE users SET package_paid=1,package_approved=1 WHERE id=?",(user_id,))
        # Gift card
        if not conn.execute("SELECT id FROM gift_cards WHERE user_id=?",(user_id,)).fetchone():
            gv = get_gift_card_val()
            conn.execute("INSERT INTO gift_cards (user_id,card_number,original_value,current_balance) VALUES (?,?,?,?)",
                         (user_id,card_no,gv,gv))
        # Get sponsor from user record
        if not sponsor_id:
            row = conn.execute("SELECT sponsor_id FROM users WHERE id=?",(user_id,)).fetchone()
            sponsor_id = row[0] if row else None
        if sponsor_id:
            build_tree(conn,user_id,sponsor_id)
            fire_commissions(conn,user_id)
            conn.execute("UPDATE users SET direct_count=direct_count+1 WHERE id=?",(sponsor_id,))
            ancs = conn.execute("SELECT ancestor_id FROM mlm_tree WHERE user_id=?",(user_id,)).fetchall()
            for a in ancs:
                conn.execute("UPDATE users SET total_team=total_team+1 WHERE id=?",(a[0],))
                check_rank(conn,a[0])
            check_rank(conn,sponsor_id)
        conn.commit()
        return True
    except Exception as e:
        conn.rollback(); print(f"Activation error: {e}"); return False
    finally: conn.close()

def migrate_db():
    """Add missing columns to existing DB without losing data"""
    conn = get_db()
    try:
        # Add missing columns if they don't exist
        new_columns = [
            ("users", "infinity_balance", "REAL DEFAULT 0"),
            ("users", "level_join_counts", "TEXT DEFAULT '{}'"),
            ("users", "package_approved", "INTEGER DEFAULT 0"),
            ("users", "payment_screenshot", "TEXT"),
            ("users", "payment_txn_id", "TEXT"),
            ("users", "payment_method", "TEXT DEFAULT 'qr'"),
            ("users", "kyc_doc", "TEXT"),
            ("users", "kyc_status", "TEXT DEFAULT 'pending'"),
            ("users", "store_name", "TEXT"),
        ]
        for table, col, col_def in new_columns:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
                conn.commit()
                print(f"  Added column: {table}.{col}")
            except Exception:
                pass  # Column already exists
        
        # Create missing tables
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS infinity_fund (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            from_user_id INTEGER,
            level_depth INTEGER NOT NULL,
            join_count_at_level INTEGER NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, description TEXT,
            offer_type TEXT DEFAULT 'joining_count',
            target_value INTEGER NOT NULL,
            start_date TEXT NOT NULL, end_date TEXT NOT NULL,
            reward_description TEXT, is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS offer_qualifiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            offer_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            joins_in_period INTEGER DEFAULT 0, qualified INTEGER DEFAULT 0,
            qualified_at TEXT, UNIQUE(offer_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS payment_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, amount REAL NOT NULL,
            method TEXT DEFAULT 'qr', screenshot TEXT, txn_id TEXT,
            store_user_id INTEGER, status TEXT DEFAULT 'pending',
            admin_note TEXT,
            created_at TEXT DEFAULT (datetime('now','localtime')),
            reviewed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS kyc_docs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, doc_type TEXT, doc_filename TEXT,
            status TEXT DEFAULT 'pending', admin_note TEXT,
            submitted_at TEXT DEFAULT (datetime('now','localtime')),
            reviewed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS payouts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, payout_amount REAL NOT NULL,
            tds_amount REAL NOT NULL, admin_fee REAL NOT NULL,
            net_amount REAL NOT NULL,
            bank_account TEXT, bank_ifsc TEXT, bank_name TEXT,
            status TEXT DEFAULT 'generated', generated_by INTEGER,
            generated_at TEXT DEFAULT (datetime('now','localtime')),
            transferred_at TEXT, notes TEXT
        );
        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, body TEXT, type TEXT DEFAULT 'info',
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS site_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT UNIQUE NOT NULL, value TEXT NOT NULL,
            updated_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS commission_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            level INTEGER UNIQUE NOT NULL, amount REAL NOT NULL
        );
        """)
        conn.commit()
    except Exception as e:
        print(f"Migration warning: {e}")
    finally:
        conn.close()

# Auto-initialize DB on any startup (works with both python3 app.py and flask run)
try:
    init_db()
    migrate_db()
except Exception as _e:
    print(f'DB init warning: {_e}')

# ══════════════════════════════════════════════════════════════
#  WEBSITE ROUTES
# ══════════════════════════════════════════════════════════════
@app.route("/")
def website_home():
    products = db_all("SELECT * FROM products WHERE is_active=1 ORDER BY rating DESC LIMIT 12")
    notices = db_all("SELECT * FROM notices WHERE is_active=1 ORDER BY id DESC LIMIT 5")
    cfg = {r["key"]:r["value"] for r in db_all("SELECT key,value FROM site_config")}
    u = current_user()
    return render_template("website/home.html", products=products, notices=notices, cfg=cfg, u=u)

@app.route("/shop")
def website_shop():
    cat = request.args.get("cat","all")
    q   = request.args.get("q","")
    sql = "SELECT * FROM products WHERE is_active=1"
    params = []
    if cat != "all": sql += " AND category=?"; params.append(cat)
    if q: sql += " AND name LIKE ?"; params.append(f"%{q}%")
    products = db_all(sql+" ORDER BY rating DESC", params)
    cats = db_all("SELECT DISTINCT category FROM products WHERE is_active=1")
    u = current_user()
    return render_template("website/shop.html", products=products, cats=cats, cat=cat, q=q, u=u)

@app.route("/product/<int:pid>")
def website_product(pid):
    p = db_row("SELECT * FROM products WHERE id=? AND is_active=1", (pid,))
    if not p: return redirect(url_for("website_shop"))
    related = db_all("SELECT * FROM products WHERE category=? AND id!=? AND is_active=1 LIMIT 4",(p["category"],pid))
    u = current_user()
    return render_template("website/product.html", p=p, related=related, u=u)

@app.route("/api/cart/add", methods=["POST"])
def cart_add():
    pid = int(request.json.get("product_id",0))
    qty = int(request.json.get("qty",1))
    prod = db_row("SELECT * FROM products WHERE id=? AND is_active=1",(pid,))
    if not prod: return jsonify({"ok":False,"error":"Product not found"})
    cart = session.get("cart",{})
    key = str(pid)
    if key in cart: cart[key]["qty"] += qty
    else: cart[key] = {"id":pid,"name":prod["name"],"price":prod["price"],"qty":qty,"image":prod.get("image_url","")}
    session["cart"] = cart
    return jsonify({"ok":True,"count":sum(v["qty"] for v in cart.values())})

@app.route("/api/cart/remove", methods=["POST"])
def cart_remove():
    pid = str(request.json.get("product_id",0))
    cart = session.get("cart",{})
    cart.pop(pid,None); session["cart"] = cart
    return jsonify({"ok":True,"count":sum(v["qty"] for v in cart.values())})

@app.route("/api/cart/update", methods=["POST"])
def cart_update():
    pid = str(request.json.get("product_id",0))
    qty = int(request.json.get("qty",1))
    cart = session.get("cart",{})
    if pid in cart:
        if qty <= 0: cart.pop(pid)
        else: cart[pid]["qty"] = qty
    session["cart"] = cart
    return jsonify({"ok":True,"count":sum(v["qty"] for v in cart.values())})

@app.route("/api/cart/count")
def cart_count():
    cart = session.get("cart",{})
    return jsonify({"count":sum(v["qty"] for v in cart.values())})

@app.route("/cart")
def website_cart():
    cart = session.get("cart",{})
    items = list(cart.values())
    subtotal = sum(i["price"]*i["qty"] for i in items)
    u = current_user()
    return render_template("website/cart.html", items=items, subtotal=subtotal, u=u)

@app.route("/checkout", methods=["GET","POST"])
def website_checkout():
    u = current_user()
    cart = session.get("cart",{})
    if not cart: return redirect(url_for("website_cart"))
    items = list(cart.values())
    subtotal = sum(i["price"]*i["qty"] for i in items)
    if request.method == "POST":
        data = request.get_json() or {}
        uid = u["id"] if u else None
        order_no = gen_order_no()
        conn = get_db()
        try:
            conn.execute("""INSERT INTO orders (order_number,user_id,customer_name,customer_mobile,customer_email,shipping_address,subtotal,total_amount,payment_method,status) VALUES (?,?,?,?,?,?,?,?,'online','confirmed')""",
                (order_no,uid,data.get("name"),data.get("mobile"),data.get("email"),data.get("address"),subtotal,subtotal))
            oid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            for item in items:
                conn.execute("INSERT INTO order_items (order_id,product_id,product_name,price,qty,total) VALUES (?,?,?,?,?,?)",
                             (oid,item["id"],item["name"],item["price"],item["qty"],item["price"]*item["qty"]))
            conn.commit(); session["cart"] = {}; session["last_order"] = order_no
            return jsonify({"ok":True,"order_number":order_no})
        except Exception as e:
            conn.rollback(); return jsonify({"ok":False,"error":str(e)})
        finally: conn.close()
    return render_template("website/checkout.html", items=items, subtotal=subtotal, u=u)

@app.route("/order-confirmed")
def order_confirmed():
    order_no = session.pop("last_order",None)
    if not order_no: return redirect(url_for("website_home"))
    order = db_row("SELECT * FROM orders WHERE order_number=?",(order_no,))
    return render_template("website/order_confirmed.html", order=order, u=current_user())

# ─── LOGIN / REGISTER ─────────────────────────────────────────
@app.route("/login", methods=["GET","POST"])
def login():
    if "user_id" in session:
        r = session.get("role","member")
        if r=="admin": return redirect(url_for("admin_dashboard"))
        if r=="store": return redirect(url_for("store_billing"))
        return redirect(url_for("dashboard"))
    if request.method=="POST":
        data=request.get_json() or {}; action=data.get("action","")
        if action=="login":
            mobile=data.get("mobile","").strip(); pw=data.get("password","")
            user=db_row("SELECT * FROM users WHERE mobile=?",(mobile,))
            if not user: return jsonify({"ok":False,"error":"Mobile number not registered"})
            if not verify_pw(pw,user["password_hash"]): return jsonify({"ok":False,"error":"Incorrect password"})
            db_run("UPDATE users SET last_login=datetime('now','localtime') WHERE id=?",(user["id"],))
            session.clear()
            session["user_id"]=user["id"]; session["is_admin"]=bool(user["is_admin"])
            session["role"]=user["role"] or "member"; session["member_id"]=user["member_id"]
            dest = url_for("admin_dashboard") if user["role"]=="admin" else (url_for("store_billing") if user["role"]=="store" else url_for("dashboard"))
            return jsonify({"ok":True,"redirect":dest})
        if action=="register":
            name=data.get("name","").strip(); mobile=data.get("mobile","").strip()
            pw=data.get("password",""); email=data.get("email","").strip()
            sponsor_mid=data.get("sponsor","").strip().upper()
            if not name or not mobile or not pw: return jsonify({"ok":False,"error":"Name, mobile and password are required"})
            if len(mobile)!=10 or not mobile.isdigit(): return jsonify({"ok":False,"error":"Enter a valid 10-digit mobile number"})
            if len(pw)<6: return jsonify({"ok":False,"error":"Password must be at least 6 characters"})
            if db_val("SELECT id FROM users WHERE mobile=?",(mobile,)): return jsonify({"ok":False,"error":"Mobile number already registered"})
            if not sponsor_mid:
                return jsonify({"ok":False,"error":"Referral/Sponsor ID is required to register"})
            s=db_row("SELECT id,package_approved FROM users WHERE member_id=?",(sponsor_mid,))
            if not s: return jsonify({"ok":False,"error":"Invalid referral code — Member ID not found"})
            if not s["package_approved"]:
                return jsonify({"ok":False,"error":"Your sponsor account is not yet activated. Please ask your sponsor to complete their package purchase first."})
            sponsor_id=s["id"]
            member_id=gen_member_id()
            try:
                uid=db_run("INSERT INTO users (member_id,name,mobile,password_hash,email,sponsor_id,role,package_paid,package_approved) VALUES (?,?,?,?,?,?,'member',0,0)",
                     (member_id,name,mobile,hash_pw(pw),email or None,sponsor_id))
                session.clear()
                session["user_id"]=uid; session["is_admin"]=False
                session["role"]="member"; session["member_id"]=member_id
                return jsonify({"ok":True,"member_id":member_id,"redirect":url_for("dashboard")})
            except Exception as e: return jsonify({"ok":False,"error":str(e)})
    ref = request.args.get("ref","")
    return render_template("website/login.html", ref=ref)

@app.route("/pay-joining", methods=["GET","POST"])
@login_required
def pay_joining():
    u = current_user()
    if u["package_approved"]: return redirect(url_for("dashboard"))
    if request.method=="POST":
        data=request.get_json() or {}
        method=data.get("method","qr")
        screenshot=data.get("screenshot","")
        txn_id=data.get("txn_id","")
        if method=="store":
            # Pay at store — just mark as pending store collection
            db_run("UPDATE users SET payment_method=? WHERE id=?",("store",u["id"]))
            db_run("INSERT INTO payment_requests (user_id,amount,method,status) VALUES (?,?,?,?)",
                   (u["id"],get_joining_fee(),"store","pending"))
            return jsonify({"ok":True,"message":"Request submitted. Visit store with your Member ID to pay."})
        if not screenshot and not txn_id:
            return jsonify({"ok":False,"error":"Please upload screenshot or enter transaction ID"})
        db_run("INSERT INTO payment_requests (user_id,amount,method,screenshot,txn_id,status) VALUES (?,?,?,?,?,?)",
               (u["id"],get_joining_fee(),method,screenshot,txn_id,"pending"))
        db_run("UPDATE users SET payment_screenshot=?,payment_txn_id=?,payment_method=? WHERE id=?",
               (screenshot,txn_id,method,u["id"]))
        return jsonify({"ok":True,"message":"Payment submitted for verification. You will be notified upon approval."})
    cfg = {r["key"]:r["value"] for r in db_all("SELECT key,value FROM site_config")}
    return render_template("website/pay_joining.html", u=u, cfg=cfg, joining_fee=get_joining_fee())

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("website_home"))

# ─── MEMBER DASHBOARD ─────────────────────────────────────────
@app.route("/dashboard")
@login_required
def dashboard():
    u=current_user()
    if u["role"]=="admin": return redirect(url_for("admin_dashboard"))
    if u["role"]=="store": return redirect(url_for("store_billing"))
    # Don't redirect - show unqualified dashboard state
    recent_tx=db_all("SELECT wt.*,c.level_depth as comm_level,u2.member_id as from_mid FROM wallet_transactions wt LEFT JOIN commissions c ON c.id=wt.reference_id AND wt.category='commission' LEFT JOIN users u2 ON u2.id=c.from_user_id WHERE wt.user_id=? ORDER BY wt.id DESC LIMIT 10",(u["id"],))
    level_summary=db_all("SELECT level_depth,COUNT(*) as cnt,SUM(amount) as total FROM commissions WHERE earner_id=? GROUP BY level_depth ORDER BY level_depth",(u["id"],))
    team_levels=db_all("SELECT level_depth,COUNT(*) as cnt FROM mlm_tree WHERE ancestor_id=? GROUP BY level_depth ORDER BY level_depth",(u["id"],))
    card=db_row("SELECT * FROM gift_cards WHERE user_id=?",(u["id"],))
    notices=db_all("SELECT * FROM notices WHERE is_active=1 ORDER BY id DESC LIMIT 3")
    payouts=db_all("SELECT * FROM payouts WHERE user_id=? ORDER BY id DESC LIMIT 5",(u["id"],))
    next_rank_n=u["current_rank"]+1; rp=0; nrj=0
    if next_rank_n<=10:
        needed=RANKS[next_rank_n]; rp=min(int((u["direct_count"]/needed)*100),100)
        nrj=max(needed-u["direct_count"],0)
    COMM = get_commissions()
    return render_template("member/dashboard.html",u=u,recent_tx=recent_tx,
        level_summary=level_summary,team_levels=team_levels,card=card,
        rank_progress=rp,next_rank_joins=nrj,next_rank_n=next_rank_n,
        notices=notices,payouts=payouts,COMM=COMM)

@app.route("/giftcard")
@login_required
def giftcard():
    u=current_user()
    # Don't redirect - show unqualified dashboard state
    card=db_row("SELECT * FROM gift_cards WHERE user_id=?",(u["id"],))
    txs=db_all("SELECT ct.* FROM card_transactions ct WHERE ct.card_id=? ORDER BY ct.id DESC LIMIT 30",(card["id"],)) if card else []
    return render_template("member/giftcard.html",u=u,card=card,txs=txs)

@app.route("/wallet")
@login_required
def wallet():
    u=current_user()
    # Don't redirect - show unqualified dashboard state
    txs=db_all("SELECT * FROM wallet_transactions WHERE user_id=? ORDER BY id DESC LIMIT 100",(u["id"],))
    payouts=db_all("SELECT * FROM payouts WHERE user_id=? ORDER BY id DESC",(u["id"],))
    level_income=db_all("SELECT level_depth,COUNT(*) as count,SUM(amount) as total FROM commissions WHERE earner_id=? GROUP BY level_depth ORDER BY level_depth",(u["id"],))
    return render_template("member/wallet.html",u=u,txs=txs,payouts=payouts,level_income=level_income)

@app.route("/kyc", methods=["GET","POST"])
@login_required
def kyc():
    u=current_user()
    if request.method=="POST":
        data=request.get_json() or {}
        doc_type=data.get("doc_type",""); doc_data=data.get("doc_data","")
        if not doc_type or not doc_data: return jsonify({"ok":False,"error":"Document type and file required"})
        db_run("UPDATE users SET kyc_doc=?,kyc_status='pending' WHERE id=?",(doc_data,u["id"]))
        db_run("INSERT INTO kyc_docs (user_id,doc_type,doc_filename) VALUES (?,?,?)",(u["id"],doc_type,doc_type))
        return jsonify({"ok":True,"message":"KYC submitted for review"})
    kyc_record=db_row("SELECT * FROM kyc_docs WHERE user_id=? ORDER BY id DESC LIMIT 1",(u["id"],))
    return render_template("member/kyc.html",u=u,kyc_record=kyc_record)

@app.route("/team")
@login_required
def team():
    u=current_user()
    # Don't redirect - show unqualified dashboard state
    directs=db_all("SELECT u.* FROM users u WHERE u.sponsor_id=? ORDER BY u.id DESC",(u["id"],))
    team_by_level=db_all("SELECT level_depth,COUNT(*) as cnt FROM mlm_tree WHERE ancestor_id=? GROUP BY level_depth ORDER BY level_depth",(u["id"],))
    total_comm=db_all("SELECT level_depth,SUM(amount) as total FROM commissions WHERE earner_id=? GROUP BY level_depth ORDER BY level_depth",(u["id"],))
    COMM = get_commissions()
    return render_template("member/team.html",u=u,directs=directs,team_by_level=team_by_level,total_comm=total_comm,COMM=COMM)

@app.route("/levels")
@login_required
def levels():
    u=current_user()
    # Don't redirect - show unqualified dashboard state
    COMM = get_commissions()
    level_data=[{"depth":d,"rate":r,
        "count":db_val("SELECT COUNT(*) FROM commissions WHERE earner_id=? AND level_depth=?",(u["id"],d)) or 0,
        "total":db_val("SELECT SUM(amount) FROM commissions WHERE earner_id=? AND level_depth=?",(u["id"],d)) or 0}
        for d,r in COMM.items()]
    return render_template("member/levels.html",u=u,level_data=level_data,COMM=COMM)

@app.route("/ranks")
@login_required
def ranks():
    return render_template("member/ranks.html",u=current_user())


@app.route("/api/me")
def api_me():
    """Return current user data for chat widget"""
    u = current_user()
    if not u:
        return jsonify({"logged_in": False})
    card = db_row("SELECT current_balance FROM gift_cards WHERE user_id=?", (u["id"],))
    return jsonify({
        "logged_in": True,
        "name": u["name"],
        "member_id": u["member_id"],
        "wallet": round(float(u["wallet_balance"] or 0), 2),
        "card_balance": round(float(card["current_balance"] if card else 0), 2),
        "team": u["total_team"] or 0,
        "direct": u["direct_count"] or 0,
        "rank": (str(u["current_rank"]) + " Star") if u["current_rank"] else "New Member",
        "kyc_status": u.get("kyc_status", "pending"),
        "package_approved": bool(u["package_approved"]),
        "role": u["role"]
    })

@app.route("/api/update_bank", methods=["POST"])
@login_required
def update_bank():
    u = current_user()
    data = request.get_json() or {}
    acc = data.get("account","").strip()
    ifsc = data.get("ifsc","").strip().upper()
    name = data.get("name","").strip()
    if not acc or not ifsc:
        return jsonify({"ok":False,"error":"Account number and IFSC are required"})
    db_run("UPDATE users SET bank_account=?,bank_ifsc=?,bank_name=? WHERE id=?",(acc,ifsc,name,u["id"]))
    return jsonify({"ok":True})

# ══════════════════════════════════════════════════════════════
#  STORE ROUTES
# ══════════════════════════════════════════════════════════════
@app.route("/store/login", methods=["GET","POST"])
def store_login():
    if "user_id" in session and session.get("role") in ("store","admin"):
        return redirect(url_for("store_billing"))
    if request.method=="POST":
        data=request.get_json() or {}
        user=db_row("SELECT * FROM users WHERE mobile=? AND role IN ('store','admin')",(data.get("mobile",""),))
        if not user or not verify_pw(data.get("password",""),user["password_hash"]):
            return jsonify({"ok":False,"error":"Invalid credentials"})
        session.clear()
        session["user_id"]=user["id"]; session["is_admin"]=bool(user["is_admin"])
        session["role"]=user["role"]; session["member_id"]=user["member_id"]
        return jsonify({"ok":True,"redirect":url_for("store_billing")})
    return render_template("store/login.html")

@app.route("/store")
@store_required
def store_billing():
    u=current_user()
    products=db_all("SELECT * FROM products WHERE is_active=1 ORDER BY category,name")
    cats = sorted(set(p["category"] for p in products))
    recent_bills=db_all("SELECT * FROM bills WHERE store_user_id=? ORDER BY id DESC LIMIT 20",(u["id"],))
    today=db_row("SELECT COUNT(*) as count,SUM(total_amount) as total FROM bills WHERE store_user_id=? AND date(created_at)=date('now','localtime')",(u["id"],))
    # Pending cash collections
    pending_cash=db_all("SELECT pr.*,u.name,u.member_id FROM payment_requests pr JOIN users u ON u.id=pr.user_id WHERE pr.method='store' AND pr.status='pending'")
    return render_template("store/billing.html",u=u,cats=cats,products=products,recent_bills=recent_bills,today_stats=today,pending_cash=pending_cash)

@app.route("/store/fetch_customer", methods=["POST"])
@store_required
def store_fetch_customer():
    q=(request.json or {}).get("query","").strip()
    user=db_row("SELECT u.*,gc.id as card_id,gc.card_number,gc.current_balance,gc.original_value FROM users u LEFT JOIN gift_cards gc ON gc.user_id=u.id WHERE (u.mobile=? OR u.member_id=?) AND u.role='member'",(q,q.upper()))
    if not user: return jsonify({"ok":False,"error":"Customer not found — check mobile or Member ID"})
    return jsonify({"ok":True,"customer":{
        "name":user["name"],"mobile":user["mobile"],"member_id":user["member_id"],
        "card_id":user["card_id"],"card_number":user["card_number"],
        "card_balance":user["current_balance"],"card_original":user["original_value"]
    }})

@app.route("/store/collect_cash", methods=["POST"])
@store_required
def store_collect_cash():
    u=current_user(); data=request.get_json() or {}
    pr_id=int(data.get("pr_id",0))
    pr=db_row("SELECT * FROM payment_requests WHERE id=? AND method='store' AND status='pending'",(pr_id,))
    if not pr: return jsonify({"ok":False,"error":"Request not found"})
    db_run("UPDATE payment_requests SET status='approved',store_user_id=?,reviewed_at=datetime('now','localtime') WHERE id=?",(u["id"],pr_id))
    activate_member(pr["user_id"], "store")
    return jsonify({"ok":True,"message":"Cash collected and membership activated"})

@app.route("/store/create_bill", methods=["POST"])
@store_required
def store_create_bill():
    u=current_user(); data=request.get_json() or {}
    items=data.get("items",[]); card_id=data.get("card_id"); discount=float(data.get("discount",0))
    cust_name=data.get("customer_name",""); cust_mob=data.get("customer_mobile","")
    if not items: return jsonify({"ok":False,"error":"Cart is empty"})
    subtotal=0; bill_items_data=[]
    for item in items:
        prod=db_row("SELECT * FROM products WHERE id=? AND is_active=1",(item["id"],))
        if not prod: return jsonify({"ok":False,"error":f"Product ID {item['id']} not found"})
        qty=int(item.get("qty",1)); total=round(prod["price"]*qty,2)
        subtotal+=total; bill_items_data.append((prod["id"],prod["name"],prod["price"],qty,total))
    after_disc=round(subtotal-discount,2)
    if after_disc<0: return jsonify({"ok":False,"error":"Discount cannot exceed bill total"})
    card_used=0; card_obj=None
    if card_id:
        card_obj=db_row("SELECT * FROM gift_cards WHERE id=? AND is_active=1",(card_id,))
        if card_obj: card_used=round(min(after_disc*CARD_MAX_PCT/100,float(card_obj["current_balance"])),2)
    cash=round(after_disc-card_used,2); bill_no=gen_bill_no()
    conn=get_db()
    try:
        conn.execute("INSERT INTO bills (bill_number,store_user_id,customer_name,customer_mobile,card_id,subtotal,discount,card_used,cash_amount,total_amount) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (bill_no,u["id"],cust_name,cust_mob,card_id,subtotal,discount,card_used,cash,after_disc))
        bill_id=conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        for pid,pname,price,qty,total in bill_items_data:
            conn.execute("INSERT INTO bill_items (bill_id,product_id,product_name,price,qty,total) VALUES (?,?,?,?,?,?)",(bill_id,pid,pname,price,qty,total))
        if card_obj and card_used>0:
            bb=float(card_obj["current_balance"]); ba=round(bb-card_used,2)
            conn.execute("UPDATE gift_cards SET current_balance=? WHERE id=?",(ba,card_id))
            conn.execute("INSERT INTO card_transactions (card_id,store_user_id,store_name,bill_id,bill_amount,card_used,cash_paid,balance_before,balance_after) VALUES (?,?,?,?,?,?,?,?,?)",
                         (card_id,u["id"],u.get("store_name","Store"),bill_id,after_disc,card_used,cash,bb,ba))
        conn.commit()
        bill=dict(conn.execute("SELECT * FROM bills WHERE id=?",(bill_id,)).fetchone())
        b_items=[dict(r) for r in conn.execute("SELECT * FROM bill_items WHERE bill_id=?",(bill_id,)).fetchall()]
        return jsonify({"ok":True,"bill":bill,"items":b_items,"card_used":card_used,"cash_amount":cash,"bill_number":bill_no})
    except Exception as e:
        conn.rollback(); return jsonify({"ok":False,"error":str(e)})
    finally: conn.close()

@app.route("/store/bill/<int:bid>")
@store_required
def store_bill_detail(bid):
    u=current_user()
    bill=db_row("SELECT b.*,u.name as store_owner FROM bills b JOIN users u ON u.id=b.store_user_id WHERE b.id=?",(bid,))
    if not bill: return "Not found",404
    items=db_all("SELECT * FROM bill_items WHERE bill_id=?",(bid,))
    card=db_row("SELECT gc.*,u2.name,u2.member_id FROM gift_cards gc JOIN users u2 ON u2.id=gc.user_id WHERE gc.id=?",(bill["card_id"],)) if bill["card_id"] else None
    return render_template("store/bill_detail.html",u=u,bill=bill,items=items,card=card)

@app.route("/store/bills")
@store_required
def store_bills():
    u=current_user()
    bills=db_all("SELECT * FROM bills WHERE store_user_id=? ORDER BY id DESC LIMIT 100",(u["id"],))
    return render_template("store/bills.html",u=u,bills=bills)

@app.route("/store/logout")
def store_logout():
    session.clear(); return redirect(url_for("store_login"))

# ══════════════════════════════════════════════════════════════
#  ADMIN ROUTES
# ══════════════════════════════════════════════════════════════
@app.route("/admin")
@admin_required
def admin_dashboard():
    u=current_user()
    stats={
        "total_members":db_val("SELECT COUNT(*) FROM users WHERE role='member' AND package_approved=1") or 0,
        "pending_members":db_val("SELECT COUNT(*) FROM users WHERE role='member' AND package_approved=0 AND package_paid=0") or 0,
        "total_stores":db_val("SELECT COUNT(*) FROM users WHERE role='store'") or 0,
        "total_revenue":(db_val("SELECT COUNT(*) FROM users WHERE package_approved=1 AND role='member'") or 0)*get_joining_fee(),
        "total_commissions":db_val("SELECT SUM(amount) FROM commissions") or 0,
        "pending_payments":db_val("SELECT COUNT(*) FROM payment_requests WHERE status='pending'") or 0,
        "pending_kyc":db_val("SELECT COUNT(*) FROM kyc_docs WHERE status='pending'") or 0,
        "today_joins":db_val("SELECT COUNT(*) FROM users WHERE date(created_at)=date('now','localtime') AND role='member'") or 0,
        "today_bills":db_val("SELECT COUNT(*) FROM bills WHERE date(created_at)=date('now','localtime')") or 0,
        "today_sales":db_val("SELECT SUM(total_amount) FROM bills WHERE date(created_at)=date('now','localtime')") or 0,
        "total_sales":db_val("SELECT SUM(total_amount) FROM bills") or 0,
        "total_payouts":db_val("SELECT SUM(payout_amount) FROM payouts") or 0,
        "wallet_total":db_val("SELECT SUM(wallet_balance) FROM users WHERE role='member'") or 0,
    }
    recent_joins=db_all("SELECT u.*,s.member_id as sponsor_mid FROM users u LEFT JOIN users s ON s.id=u.sponsor_id WHERE u.role='member' ORDER BY u.id DESC LIMIT 8")
    recent_bills=db_all("SELECT b.*,u.name as store_nm FROM bills b JOIN users u ON u.id=b.store_user_id ORDER BY b.id DESC LIMIT 8")
    pending_payments=db_all("SELECT pr.*,u.name,u.member_id,u.mobile FROM payment_requests pr JOIN users u ON u.id=pr.user_id WHERE pr.status='pending' ORDER BY pr.id DESC LIMIT 10")
    return render_template("admin/dashboard.html",u=u,stats=stats,recent_joins=recent_joins,recent_bills=recent_bills,pending_payments=pending_payments)

@app.route("/admin/qualify_member", methods=["POST"])
@admin_required
def admin_qualify_member():
    import random as _r, string as _s
    data = request.get_json() or {}
    uid = int(data.get("user_id", 0))
    user = db_row("SELECT * FROM users WHERE id=?", (uid,))
    if not user: return jsonify({"ok":False,"error":"User not found"})
    if user["package_approved"]: return jsonify({"ok":False,"error":"Already qualified"})
    conn = get_db()
    try:
        card_no = ' '.join(''.join(_r.choices(_s.digits,k=4)) for _ in range(4))
        gv = get_gift_card_val()
        # ONLY activate - NO tree building, NO commissions, NO upline updates
        conn.execute("UPDATE users SET package_paid=1,package_approved=1 WHERE id=?",(uid,))
        if not conn.execute("SELECT id FROM gift_cards WHERE user_id=?",(uid,)).fetchone():
            conn.execute("INSERT INTO gift_cards (user_id,card_number,original_value,current_balance) VALUES (?,?,?,?)",(uid,card_no,gv,gv))
        conn.commit()
        return jsonify({"ok":True,"message":f"Member {user['member_id']} qualified for free. No commissions fired to uplines."})
    except Exception as e:
        conn.rollback(); return jsonify({"ok":False,"error":str(e)})
    finally: conn.close()

@app.route("/admin/offers", methods=["GET","POST"])
@admin_required
def admin_offers():
    if request.method == "POST":
        data = request.get_json() or {}
        action = data.get("action","")
        if action == "create":
            db_run("INSERT INTO offers (title,description,offer_type,target_value,start_date,end_date,reward_description) VALUES (?,?,?,?,?,?,?)",
                   (data.get("title",""),data.get("description",""),
                    data.get("offer_type","joining_count"),
                    int(data.get("target_value",10)),
                    data.get("start_date",""),data.get("end_date",""),
                    data.get("reward_description","")))
            return jsonify({"ok":True})
        if action == "toggle":
            db_run("UPDATE offers SET is_active=CASE WHEN is_active=1 THEN 0 ELSE 1 END WHERE id=?",(int(data.get("id",0)),))
            return jsonify({"ok":True})
        if action == "delete":
            db_run("DELETE FROM offers WHERE id=?",(int(data.get("id",0)),))
            return jsonify({"ok":True})
        if action == "check_qualifiers":
            oid = int(data.get("offer_id",0))
            offer = db_row("SELECT * FROM offers WHERE id=?",(oid,))
            if not offer: return jsonify({"ok":False,"error":"Offer not found"})
            qualifiers = db_all(
                "SELECT u.id,u.name,u.member_id,u.mobile,COUNT(DISTINCT t.user_id) as joins_in_period "
                "FROM users u JOIN mlm_tree t ON t.ancestor_id=u.id AND t.level_depth=1 "
                "JOIN users nu ON nu.id=t.user_id "
                "WHERE nu.created_at BETWEEN ? AND ? AND u.package_approved=1 "
                "GROUP BY u.id HAVING joins_in_period >= ? ORDER BY joins_in_period DESC",
                (offer["start_date"]+" 00:00:00", offer["end_date"]+" 23:59:59", offer["target_value"]))
            return jsonify({"ok":True,"qualifiers":qualifiers,"offer":dict(offer)})
    offers = db_all("SELECT * FROM offers ORDER BY id DESC")
    return render_template("admin/offers.html", u=current_user(), offers=offers)

@app.route("/admin/infinity_fund")
@admin_required
def admin_infinity_fund():
    total = db_val("SELECT SUM(amount) FROM infinity_fund") or 0
    records = db_all("SELECT inf.*,u.name,u.member_id,u2.member_id as from_mid FROM infinity_fund inf JOIN users u ON u.id=inf.user_id LEFT JOIN users u2 ON u2.id=inf.from_user_id ORDER BY inf.id DESC LIMIT 100")
    by_level = db_all("SELECT level_depth,COUNT(*) as count,SUM(amount) as total FROM infinity_fund GROUP BY level_depth ORDER BY level_depth")
    return render_template("admin/infinity_fund.html", u=current_user(), total=total, records=records, by_level=by_level)

@app.route("/admin/users")
@admin_required
def admin_users():
    u=current_user(); q=request.args.get("q",""); role=request.args.get("role","all")
    sql="SELECT u.*,s.member_id as sponsor_mid FROM users u LEFT JOIN users s ON s.id=u.sponsor_id WHERE u.is_admin=0"
    params=[]
    if q: sql+=" AND (u.name LIKE ? OR u.mobile LIKE ? OR u.member_id LIKE ?)"; params+=[f"%{q}%"]*3
    if role!="all": sql+=" AND u.role=?"; params.append(role)
    sql+=" ORDER BY u.id DESC LIMIT 300"
    users=db_all(sql,params)
    return render_template("admin/users.html",u=u,users=users,q=q,role=role)

@app.route("/admin/payments", methods=["GET","POST"])
@admin_required
def admin_payments():
    if request.method=="POST":
        data=request.get_json() or {}; pr_id=int(data.get("pr_id",0)); action=data.get("action","")
        pr=db_row("SELECT * FROM payment_requests WHERE id=?",(pr_id,))
        if not pr: return jsonify({"ok":False,"error":"Not found"})
        if action=="approve":
            db_run("UPDATE payment_requests SET status='approved',reviewed_at=datetime('now','localtime') WHERE id=?",(pr_id,))
            activate_member(pr["user_id"])
            return jsonify({"ok":True,"message":"Payment approved and member activated"})
        if action=="reject":
            db_run("UPDATE payment_requests SET status='rejected',admin_note=?,reviewed_at=datetime('now','localtime') WHERE id=?",(data.get("note",""),pr_id))
            return jsonify({"ok":True})
    prs=db_all("SELECT pr.*,u.name,u.member_id,u.mobile,u.email FROM payment_requests pr JOIN users u ON u.id=pr.user_id ORDER BY pr.id DESC LIMIT 100")
    return render_template("admin/payments.html",u=current_user(),prs=prs)

@app.route("/admin/kyc", methods=["GET","POST"])
@admin_required
def admin_kyc():
    if request.method=="POST":
        data=request.get_json() or {}; kid=int(data.get("kyc_id",0)); action=data.get("action","")
        if action=="approve":
            db_run("UPDATE kyc_docs SET status='approved',reviewed_at=datetime('now','localtime') WHERE id=?",(kid,))
            kyc=db_row("SELECT user_id FROM kyc_docs WHERE id=?",(kid,))
            if kyc: db_run("UPDATE users SET kyc_status='approved' WHERE id=?",(kyc["user_id"],))
            return jsonify({"ok":True})
        if action=="reject":
            db_run("UPDATE kyc_docs SET status='rejected',admin_note=?,reviewed_at=datetime('now','localtime') WHERE id=?",(data.get("note",""),kid))
            kyc=db_row("SELECT user_id FROM kyc_docs WHERE id=?",(kid,))
            if kyc: db_run("UPDATE users SET kyc_status='rejected' WHERE id=?",(kyc["user_id"],))
            return jsonify({"ok":True})
    docs=db_all("SELECT kd.*,u.name,u.member_id,u.mobile FROM kyc_docs kd JOIN users u ON u.id=kd.user_id ORDER BY kd.id DESC LIMIT 100")
    return render_template("admin/kyc.html",u=current_user(),docs=docs)

@app.route("/admin/payouts", methods=["GET","POST"])
@admin_required
def admin_payouts():
    admin=current_user()
    if request.method=="POST":
        data=request.get_json() or {}; action=data.get("action","")
        if action=="generate_single":
            uid=int(data.get("user_id",0))
            user=db_row("SELECT * FROM users WHERE id=?",(uid,))
            if not user: return jsonify({"ok":False,"error":"User not found"})
            amt=float(user["wallet_balance"])
            if amt<=0: return jsonify({"ok":False,"error":"No balance to payout"})
            tds=round(amt*TDS_PCT/100,2); fee=round(amt*ADMIN_FEE_PCT/100,2); net=round(amt-tds-fee,2)
            conn=get_db()
            try:
                conn.execute("INSERT INTO payouts (user_id,payout_amount,tds_amount,admin_fee,net_amount,bank_account,bank_ifsc,bank_name,status,generated_by) VALUES (?,?,?,?,?,?,?,?,'generated',?)",
                             (uid,amt,tds,fee,net,user["bank_account"],user["bank_ifsc"],user["bank_name"],admin["id"]))
                pid=conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                row=conn.execute("SELECT wallet_balance FROM users WHERE id=?",(uid,)).fetchone()
                before=float(row[0])
                conn.execute("UPDATE users SET wallet_balance=0,total_withdrawn=total_withdrawn+? WHERE id=?",(amt,uid))
                conn.execute("INSERT INTO wallet_transactions (user_id,type,category,amount,balance_before,balance_after,description,reference_id) VALUES (?,?,?,?,?,?,?,?)",
                             (uid,'debit','payout',amt,before,0,f"Payout generated — Net ₹{net:.2f} (TDS ₹{tds:.2f} + Fee ₹{fee:.2f})",pid))
                conn.commit()
                return jsonify({"ok":True,"payout_id":pid,"net":net,"tds":tds,"fee":fee})
            except Exception as e:
                conn.rollback(); return jsonify({"ok":False,"error":str(e)})
            finally: conn.close()

        if action=="generate_all":
            # Generate payout for ALL members with balance > 0
            members=db_all("SELECT * FROM users WHERE role='member' AND wallet_balance>0")
            conn=get_db(); count=0; total_net=0
            try:
                for user in members:
                    amt=float(user["wallet_balance"])
                    tds=round(amt*TDS_PCT/100,2); fee=round(amt*ADMIN_FEE_PCT/100,2); net=round(amt-tds-fee,2)
                    conn.execute("INSERT INTO payouts (user_id,payout_amount,tds_amount,admin_fee,net_amount,bank_account,bank_ifsc,bank_name,status,generated_by) VALUES (?,?,?,?,?,?,?,?,'generated',?)",
                                 (user["id"],amt,tds,fee,net,user["bank_account"],user["bank_ifsc"],user["bank_name"],admin["id"]))
                    pid=conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                    conn.execute("UPDATE users SET wallet_balance=0,total_withdrawn=total_withdrawn+? WHERE id=?",(amt,user["id"]))
                    conn.execute("INSERT INTO wallet_transactions (user_id,type,category,amount,balance_before,balance_after,description,reference_id) VALUES (?,?,?,?,?,?,?,?)",
                                 (user["id"],'debit','payout',amt,amt,0,f"Payout generated — Net ₹{net:.2f}",pid))
                    count+=1; total_net+=net
                conn.commit()
                return jsonify({"ok":True,"count":count,"total_net":round(total_net,2)})
            except Exception as e:
                conn.rollback(); return jsonify({"ok":False,"error":str(e)})
            finally: conn.close()

        if action=="mark_transferred":
            pid=int(data.get("payout_id",0))
            db_run("UPDATE payouts SET status='transferred',transferred_at=datetime('now','localtime'),notes=? WHERE id=?",(data.get("notes",""),pid))
            return jsonify({"ok":True})

    payouts=db_all("SELECT p.*,u.name,u.member_id,u.mobile FROM payouts p JOIN users u ON u.id=p.user_id ORDER BY p.id DESC LIMIT 200")
    members_with_balance=db_all("SELECT * FROM users WHERE role='member' AND wallet_balance>0 ORDER BY wallet_balance DESC")
    total_pending=db_val("SELECT SUM(wallet_balance) FROM users WHERE role='member' AND wallet_balance>0") or 0
    return render_template("admin/payouts.html",u=admin,payouts=payouts,members_with_balance=members_with_balance,total_pending=total_pending)

@app.route("/admin/payouts/export")
@admin_required
def admin_payouts_export():
    payouts=db_all("SELECT p.*,u.name,u.member_id,u.mobile,u.bank_account,u.bank_ifsc,u.bank_name FROM payouts p JOIN users u ON u.id=p.user_id ORDER BY p.id DESC")
    output=io.StringIO()
    w=csv.writer(output)
    w.writerow(["Payout ID","Member ID","Name","Mobile","Bank Account","IFSC","Bank Name","Gross Amount","TDS","Admin Fee","Net Amount","Status","Generated At","Transferred At"])
    for p in payouts:
        w.writerow([p["id"],p["member_id"],p["name"],p["mobile"],p.get("bank_account",""),p.get("bank_ifsc",""),p.get("bank_name",""),p["payout_amount"],p["tds_amount"],p["admin_fee"],p["net_amount"],p["status"],p["generated_at"],p.get("transferred_at","")])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()), mimetype="text/csv", as_attachment=True,
                     download_name=f"payouts_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.csv")

@app.route("/admin/create_store_user", methods=["POST"])
@admin_required
def admin_create_store_user():
    data=request.get_json() or {}
    name=data.get("name","").strip(); mobile=data.get("mobile","").strip()
    password=data.get("password","").strip(); store_name=data.get("store_name","").strip()
    if not name or not mobile or not password: return jsonify({"ok":False,"error":"All fields are required"})
    if len(mobile)!=10 or not mobile.isdigit(): return jsonify({"ok":False,"error":"Enter valid 10-digit mobile"})
    if db_val("SELECT id FROM users WHERE mobile=?",(mobile,)): return jsonify({"ok":False,"error":"Mobile already registered"})
    max_id=db_val("SELECT MAX(CAST(member_id AS INTEGER)) FROM users WHERE member_id GLOB '[0-9]*'") or 100000
    mid=str(int(max_id)+1)
    try:
        db_run("INSERT INTO users (member_id,name,mobile,password_hash,role,package_paid,package_approved,store_name) VALUES (?,?,?,?,'store',1,1,?)",
               (mid,name,mobile,hash_pw(password),store_name or f"{name} Store"))
        return jsonify({"ok":True,"member_id":mid})
    except Exception as e: return jsonify({"ok":False,"error":str(e)})

@app.route("/admin/products", methods=["GET","POST"])
@admin_required
def admin_products():
    u=current_user()
    if request.method=="POST":
        data=request.get_json() or {}; action=data.get("action","")
        if action in ("add","update"):
            name=data.get("name","").strip(); price=float(data.get("price",0) or 0)
            if not name or price<=0: return jsonify({"ok":False,"error":"Name and price required"})
            if action=="add":
                pid=db_run("INSERT INTO products (name,category,description,price,original_price,unit,stock,badge,rating,image_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (name,data.get("category","General"),data.get("description",""),price,
                            float(data.get("original_price",0) or 0) or None,
                            data.get("unit","bottle"),int(data.get("stock",999) or 999),
                            data.get("badge","") or None,float(data.get("rating",4.5) or 4.5),
                            data.get("image_url","") or None))
                return jsonify({"ok":True,"id":pid})
            else:
                pid=int(data.get("id",0))
                db_run("UPDATE products SET name=?,category=?,description=?,price=?,original_price=?,unit=?,stock=?,badge=?,rating=?,image_url=? WHERE id=?",
                       (name,data.get("category","General"),data.get("description",""),price,
                        float(data.get("original_price",0) or 0) or None,
                        data.get("unit","bottle"),int(data.get("stock",999) or 999),
                        data.get("badge","") or None,float(data.get("rating",4.5) or 4.5),
                        data.get("image_url","") or None, pid))
                return jsonify({"ok":True})
        if action=="toggle":
            pid=int(data.get("id",0))
            db_run("UPDATE products SET is_active=CASE WHEN is_active=1 THEN 0 ELSE 1 END WHERE id=?",(pid,))
            return jsonify({"ok":True})
        if action=="delete":
            pid=int(data.get("id",0))
            db_run("DELETE FROM products WHERE id=?",(pid,))
            return jsonify({"ok":True})
    products=db_all("SELECT * FROM products ORDER BY category,name")
    return render_template("admin/products.html",u=u,products=products)

@app.route("/admin/notices", methods=["GET","POST"])
@admin_required
def admin_notices():
    if request.method=="POST":
        data=request.get_json() or {}; action=data.get("action","")
        if action=="add":
            db_run("INSERT INTO notices (title,body,type) VALUES (?,?,?)",(data.get("title",""),data.get("body",""),data.get("type","info")))
            return jsonify({"ok":True})
        if action=="toggle":
            nid=int(data.get("id",0))
            db_run("UPDATE notices SET is_active=CASE WHEN is_active=1 THEN 0 ELSE 1 END WHERE id=?",(nid,))
            return jsonify({"ok":True})
        if action=="delete":
            db_run("DELETE FROM notices WHERE id=?",(int(data.get("id",0)),))
            return jsonify({"ok":True})
    notices=db_all("SELECT * FROM notices ORDER BY id DESC")
    return render_template("admin/notices.html",u=current_user(),notices=notices)

@app.route("/admin/settings", methods=["GET","POST"])
@admin_required
def admin_settings():
    if request.method=="POST":
        data=request.get_json() or {}; action=data.get("action","")
        if action=="update_config":
            for k,v in data.get("config",{}).items():
                set_config(k,v)
            return jsonify({"ok":True,"message":"Settings saved"})
        if action=="update_commissions":
            for lvl,amt in data.get("commissions",{}).items():
                lvl=int(lvl); amt=float(amt)
                if db_val("SELECT id FROM commission_config WHERE level=?",(lvl,)):
                    db_run("UPDATE commission_config SET amount=? WHERE level=?",(amt,lvl))
                else:
                    db_run("INSERT INTO commission_config (level,amount) VALUES (?,?)",(lvl,amt))
            return jsonify({"ok":True,"message":"Commission structure updated"})
    cfg={r["key"]:r["value"] for r in db_all("SELECT key,value FROM site_config")}
    comms=db_all("SELECT * FROM commission_config ORDER BY level")
    return render_template("admin/settings.html",u=current_user(),cfg=cfg,comms=comms)

@app.route("/admin/cms", methods=["GET","POST"])
@admin_required
def admin_cms():
    if request.method=="POST":
        data=request.get_json() or {}
        for k,v in data.get("updates",{}).items():
            set_config(k,v)
        return jsonify({"ok":True,"message":"Website content updated successfully"})
    cfg={r["key"]:r["value"] for r in db_all("SELECT key,value FROM site_config")}
    return render_template("admin/cms.html",u=current_user(),cfg=cfg)

@app.route("/admin/sales")
@admin_required
def admin_sales():
    u=current_user()
    bills=db_all("SELECT b.*,u.name as store_nm,u.store_name FROM bills b JOIN users u ON u.id=b.store_user_id ORDER BY b.id DESC LIMIT 200")
    orders=db_all("SELECT o.*,u.name as uname FROM orders o LEFT JOIN users u ON u.id=o.user_id ORDER BY o.id DESC LIMIT 100")
    store_stats=db_all("SELECT u.name,u.store_name,u.member_id,COUNT(b.id) as bill_count,SUM(b.total_amount) as total_sales,SUM(b.card_used) as card_total,SUM(b.cash_amount) as cash_total FROM users u LEFT JOIN bills b ON b.store_user_id=u.id WHERE u.role='store' GROUP BY u.id ORDER BY total_sales DESC")
    return render_template("admin/sales.html",u=u,bills=bills,orders=orders,store_stats=store_stats)

@app.route("/admin/commissions")
@admin_required
def admin_commissions():
    by_level=db_all("SELECT level_depth,COUNT(*) as count,SUM(amount) as total FROM commissions GROUP BY level_depth ORDER BY level_depth")
    recent=db_all("SELECT c.*,e.name as earner_name,e.member_id as earner_mid,f.member_id as from_mid FROM commissions c JOIN users e ON e.id=c.earner_id JOIN users f ON f.id=c.from_user_id ORDER BY c.id DESC LIMIT 50")
    return render_template("admin/commissions.html",u=current_user(),by_level=by_level,recent=recent)

@app.route("/admin/user/<int:uid>")
@admin_required
def admin_user_detail(uid):
    member=db_row("SELECT * FROM users WHERE id=?",(uid,))
    card=db_row("SELECT * FROM gift_cards WHERE user_id=?",(uid,))
    txs=db_all("SELECT * FROM wallet_transactions WHERE user_id=? ORDER BY id DESC LIMIT 50",(uid,))
    payouts=db_all("SELECT * FROM payouts WHERE user_id=? ORDER BY id DESC",(uid,))
    comms=db_all("SELECT c.*,u2.member_id as from_mid FROM commissions c JOIN users u2 ON u2.id=c.from_user_id WHERE c.earner_id=? ORDER BY c.id DESC LIMIT 30",(uid,))
    return render_template("admin/user_detail.html",u=current_user(),member=member,card=card,txs=txs,payouts=payouts,comms=comms)

@app.route("/admin/adjust_wallet", methods=["POST"])
@admin_required
def admin_adjust_wallet():
    data=request.get_json() or {}; uid=int(data.get("user_id",0)); amt=float(data.get("amount",0))
    conn=get_db()
    try:
        if data.get("action")=="credit": credit_wallet(conn,uid,amt,"bonus",data.get("note","Admin credit"))
        else:
            if not debit_wallet(conn,uid,amt,"adjustment",data.get("note","Admin debit")):
                return jsonify({"ok":False,"error":"Insufficient balance"})
        conn.commit(); return jsonify({"ok":True})
    except Exception as e: conn.rollback(); return jsonify({"ok":False,"error":str(e)})
    finally: conn.close()

@app.route("/admin/backup")
@admin_required
def admin_backup():
    """Export full SQLite database as downloadable file"""
    import shutil, tempfile
    tmp=tempfile.mktemp(suffix=".db")
    shutil.copy2(DB_PATH, tmp)
    return send_file(tmp, as_attachment=True,
                     download_name=f"renmark_backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.db",
                     mimetype="application/octet-stream")

@app.route("/admin/backup/export_csv")
@admin_required
def admin_export_csv():
    """Export all tables as CSV zip"""
    buf=io.BytesIO()
    tables=["users","commissions","payouts","wallet_transactions","bills","bill_items","orders","order_items","gift_cards","card_transactions","payment_requests","kyc_docs","notices"]
    with zipfile.ZipFile(buf,"w") as zf:
        for tbl in tables:
            try:
                rows=db_all(f"SELECT * FROM {tbl}")
                if not rows: continue
                csv_buf=io.StringIO()
                w=csv.DictWriter(csv_buf, fieldnames=rows[0].keys())
                w.writeheader(); w.writerows(rows)
                zf.writestr(f"{tbl}.csv", csv_buf.getvalue())
            except: pass
    buf.seek(0)
    return send_file(buf, as_attachment=True,
                     download_name=f"renmark_data_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.zip",
                     mimetype="application/zip")

@app.route("/admin/logout")
def admin_logout():
    session.clear(); return redirect(url_for("login"))

if __name__=="__main__":
    init_db()
    print("\n"+"="*58)
    print("  Renmark Biz — MLM + Wellness Platform v4")
    print("  Website:  http://localhost:5000")
    print("  Member:   http://localhost:5000/login")
    print("  Admin:    http://localhost:5000/admin   → 9999999999 / Admin@123")
    print("  Store:    http://localhost:5000/store/login")
    print("="*58+"\n")
    app.run(debug=True, host="0.0.0.0", port=5000)
