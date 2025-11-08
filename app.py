
import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime, date

DB_PATH = "inventory.db"

def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        category TEXT,
        unit TEXT DEFAULT 'pcs',
        selling_price REAL DEFAULT 0.0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS purchases(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        qty REAL NOT NULL,
        cost_price REAL DEFAULT 0.0,
        bill_no TEXT,
        supplier TEXT,
        purchased_at TEXT DEFAULT CURRENT_TIMESTAMP,
        notes TEXT
    );""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS sales(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        qty REAL NOT NULL,
        selling_price REAL,
        invoice_no TEXT,
        customer TEXT,
        sold_at TEXT DEFAULT CURRENT_TIMESTAMP,
        notes TEXT
    );""")
    conn.commit()
    conn.close()

@st.cache_data(ttl=60)
def load_products():
    with get_conn() as conn:
        return pd.read_sql_query("SELECT * FROM products ORDER BY name", conn)

def get_stock(product_id: int) -> float:
    with get_conn() as conn:
        p = conn.execute("SELECT COALESCE(SUM(qty),0) FROM purchases WHERE product_id=?", (product_id,)).fetchone()[0]
        s = conn.execute("SELECT COALESCE(SUM(qty),0) FROM sales WHERE product_id=?", (product_id,)).fetchone()[0]
        return (p or 0) - (s or 0)

def stock_df():
    prods = load_products()
    if prods.empty:
        return pd.DataFrame(columns=["Product","Category","Unit","In Stock","Selling Price"])
    prods["In Stock"] = prods["id"].apply(get_stock)
    return prods.rename(columns={"name":"Product","category":"Category","unit":"Unit","selling_price":"Selling Price"})[
        ["Product","Category","Unit","In Stock","Selling Price"]
    ]

def save_product(name, category, unit, price):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO products(name, category, unit, selling_price) VALUES(?,?,?,?)",
                     (name.strip(), category.strip() if category else None, unit.strip() if unit else "pcs", float(price or 0)))
        conn.commit()

def update_product(product_id, name, category, unit, price):
    with get_conn() as conn:
        conn.execute("""UPDATE products SET name=?, category=?, unit=?, selling_price=? WHERE id=?""",
                     (name, category, unit, float(price or 0), product_id))
        conn.commit()

def delete_product(product_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM products WHERE id=?", (product_id,))
        conn.commit()

def add_purchase(product_id, qty, cp, bill_no, supplier, when, notes):
    with get_conn() as conn:
        conn.execute("""INSERT INTO purchases(product_id, qty, cost_price, bill_no, supplier, purchased_at, notes)
                        VALUES(?,?,?,?,?,?,?)""",
                     (product_id, float(qty), float(cp or 0), bill_no, supplier, when, notes))
        conn.commit()

def add_sale(product_id, qty, sp, invoice_no, customer, when, notes):
    with get_conn() as conn:
        conn.execute("""INSERT INTO sales(product_id, qty, selling_price, invoice_no, customer, sold_at, notes)
                        VALUES(?,?,?,?,?,?,?)""",
                     (product_id, float(qty), float(sp or 0), invoice_no, customer, when, notes))
        conn.commit()

def list_purchases(date_from=None, date_to=None):
    query = """SELECT p.id, pr.name as product, p.qty, p.cost_price, p.bill_no, p.supplier, p.purchased_at, p.notes
               FROM purchases p JOIN products pr ON pr.id=p.product_id"""
    filters = []
    params = []
    if date_from:
        filters.append("DATE(p.purchased_at) >= DATE(?)")
        params.append(date_from)
    if date_to:
        filters.append("DATE(p.purchased_at) <= DATE(?)")
        params.append(date_to)
    if filters:
        query += " WHERE " + " AND ".join(filters)
    query += " ORDER BY p.purchased_at DESC"
    with get_conn() as conn:
        return pd.read_sql_query(query, conn, params=params)

def list_sales(date_from=None, date_to=None):
    query = """SELECT s.id, pr.name as product, s.qty, s.selling_price, s.invoice_no, s.customer, s.sold_at, s.notes
               FROM sales s JOIN products pr ON pr.id=s.product_id"""
    filters = []
    params = []
    if date_from:
        filters.append("DATE(s.sold_at) >= DATE(?)")
        params.append(date_from)
    if date_to:
        filters.append("DATE(s.sold_at) <= DATE(?)")
        params.append(date_to)
    if filters:
        query += " WHERE " + " AND ".join(filters)
    query += " ORDER BY s.sold_at DESC"
    with get_conn() as conn:
        return pd.read_sql_query(query, conn, params=params)

def simple_kpis():
    sd = stock_df()
    total_items = len(sd)
    total_qty = sd["In Stock"].sum() if not sd.empty else 0
    inventory_value = (sd["In Stock"] * sd["Selling Price"].fillna(0)).sum() if not sd.empty else 0
    return total_items, total_qty, inventory_value

def reset_cache():
    load_products.clear()

def main():
    st.set_page_config(page_title="Simple Inventory", page_icon="📦", layout="wide")
    init_db()
    st.title("📦 Simple Inventory App")

    tabs = st.tabs(["1) Dashboard", "2) Products", "3) Purchase", "4) Sales", "5) Stock", "6) Reports", "7) Settings"])

    # 1) Dashboard
    with tabs[0]:
        items, qty, value = simple_kpis()
        c1, c2, c3 = st.columns(3)
        c1.metric("Total Products", items)
        c2.metric("Total Stock (all items)", f"{qty:.2f}")
        c3.metric("Est. Inventory Value", f"₹ {value:,.2f}")
        st.caption("Inventory value uses each product's Selling Price × In Stock.")

        st.subheader("Quick Stock Snapshot")
        st.dataframe(stock_df(), use_container_width=True)

    # 2) Products
    with tabs[1]:
        st.subheader("Add / Edit Products")
        prods = load_products()
        with st.form("add_prod"):
            c1, c2, c3, c4 = st.columns(4)
            name = c1.text_input("Product name*")
            category = c2.text_input("Category")
            unit = c3.text_input("Unit", value="pcs")
            price = c4.number_input("Selling price", min_value=0.0, step=1.0)
            submitted = st.form_submit_button("Save Product")
            if submitted:
                if not name.strip():
                    st.error("Name is required.")
                else:
                    save_product(name, category, unit, price)
                    st.success("Saved.")
                    reset_cache()
        st.divider()
        if not prods.empty:
            st.write("Existing Products")
            st.dataframe(prods[["id","name","category","unit","selling_price","created_at"]], use_container_width=True)
            st.write("Edit / Delete")
            sel = st.selectbox("Choose product", options=prods["id"], format_func=lambda i: prods.set_index("id").loc[i, "name"])
            if sel:
                rec = prods[prods["id"]==sel].iloc[0]
                n = st.text_input("Name", rec["name"])
                cat = st.text_input("Category", rec["category"] or "")
                un = st.text_input("Unit", rec["unit"] or "pcs")
                pr = st.number_input("Selling Price", min_value=0.0, value=float(rec["selling_price"] or 0), step=1.0)
                colA, colB = st.columns(2)
                if colA.button("Update"):
                    update_product(int(sel), n, cat, un, pr)
                    st.success("Updated.")
                    reset_cache()
                if colB.button("Delete", type="primary"):
                    delete_product(int(sel))
                    st.success("Deleted.")
                    reset_cache()

    # 3) Purchase
    with tabs[2]:
        st.subheader("Record Purchase")
        prods = load_products()
        if prods.empty:
            st.info("Add a product first in the Products tab.")
        else:
            c1, c2 = st.columns(2)
            prod = c1.selectbox("Product", options=prods["id"], format_func=lambda i: prods.set_index("id").loc[i, "name"])
            qty = c2.number_input("Quantity (+)", min_value=0.0, step=1.0)
            c3, c4, c5 = st.columns(3)
            cp = c3.number_input("Cost price (per unit)", min_value=0.0, step=1.0)
            bill = c4.text_input("Bill No.")
            supplier = c5.text_input("Supplier")
            c6, c7 = st.columns(2)
            when = c6.date_input("Purchased on", value=date.today())
            notes = c7.text_input("Notes")
            if st.button("Add Purchase"):
                if qty <= 0:
                    st.error("Quantity must be > 0")
                else:
                    add_purchase(int(prod), qty, cp, bill, supplier, when.isoformat(), notes)
                    st.success("Purchase recorded. Stock increased.")
                    reset_cache()
        st.divider()
        st.subheader("Recent Purchases")
        dfp = list_purchases()
        st.dataframe(dfp, use_container_width=True)

    # 4) Sales
    with tabs[3]:
        st.subheader("Record Sale")
        prods = load_products()
        if prods.empty:
            st.info("Add a product first.")
        else:
            c1, c2 = st.columns(2)
            prod = c1.selectbox("Product", options=prods["id"], format_func=lambda i: prods.set_index("id").loc[i, "name"], key="sale_prod")
            qty = c2.number_input("Quantity (-)", min_value=0.0, step=1.0, key="sale_qty")
            c3, c4, c5 = st.columns(3)
            sp = c3.number_input("Selling price (per unit)", min_value=0.0, step=1.0, key="sale_sp")
            invoice = c4.text_input("Invoice No.", key="sale_inv")
            cust = c5.text_input("Customer", key="sale_cust")
            c6, c7 = st.columns(2)
            when = c6.date_input("Sold on", value=date.today(), key="sale_date")
            notes = c7.text_input("Notes", key="sale_notes")
            if st.button("Add Sale"):
                # basic stock check
                current = get_stock(int(prod))
                if qty <= 0:
                    st.error("Quantity must be > 0")
                elif qty > current:
                    st.warning(f"Not enough stock. Available: {current:.2f}")
                else:
                    add_sale(int(prod), qty, sp, invoice, cust, when.isoformat(), notes)
                    st.success("Sale recorded. Stock decreased.")
                    reset_cache()
        st.divider()
        st.subheader("Recent Sales")
        dfs = list_sales()
        st.dataframe(dfs, use_container_width=True)

    # 5) Stock
    with tabs[4]:
        st.subheader("Current Stock")
        s = stock_df()
        st.dataframe(s, use_container_width=True)
        csv = s.to_csv(index=False).encode("utf-8")
        st.download_button("Download Stock CSV", data=csv, file_name="stock.csv", mime="text/csv")

    # 6) Reports
    with tabs[5]:
        st.subheader("Simple Reports")
        col1, col2 = st.columns(2)
        dfrom = col1.date_input("From", value=date.today().replace(day=1))
        dto = col2.date_input("To", value=date.today())
        st.write("**Purchases**")
        dfp = list_purchases(dfrom.isoformat(), dto.isoformat())
        st.dataframe(dfp, use_container_width=True)
        st.write("**Sales**")
        dfs = list_sales(dfrom.isoformat(), dto.isoformat())
        st.dataframe(dfs, use_container_width=True)

        # Summary
        st.write("**Summary**")
        total_purchase_qty = dfp["qty"].sum() if not dfp.empty else 0
        total_purchase_amount = (dfp["qty"] * dfp["cost_price"]).sum() if not dfp.empty else 0
        total_sales_qty = dfs["qty"].sum() if not dfs.empty else 0
        total_sales_amount = (dfs["qty"] * dfs["selling_price"]).sum() if not dfs.empty else 0
        c1, c2 = st.columns(2)
        c1.metric("Purchased Qty", f"{total_purchase_qty:.2f}")
        c1.metric("Purchased Amount", f"₹ {total_purchase_amount:,.2f}")
        c2.metric("Sold Qty", f"{total_sales_qty:.2f}")
        c2.metric("Sales Amount", f"₹ {total_sales_amount:,.2f}")

    # 7) Settings
    with tabs[6]:
        st.subheader("Settings & Utilities")
        st.caption("SQLite database is stored locally as inventory.db in the same folder.")
        if st.button("Download Backup (DB)"):
            with open(DB_PATH, "rb") as f:
                st.download_button("Click to download inventory.db", f, file_name="inventory.db")
        st.write("Reset options")
        warn = st.checkbox("I understand this will erase all data.")
        if st.button("Erase ALL data"):
            if warn:
                with get_conn() as conn:
                    conn.execute("DELETE FROM purchases")
                    conn.execute("DELETE FROM sales")
                    conn.execute("DELETE FROM products")
                    conn.commit()
                reset_cache()
                st.success("All data erased.")
            else:
                st.warning("Please tick the checkbox to confirm.")

if __name__ == "__main__":
    main()
