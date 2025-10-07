import streamlit as st
import requests
import pandas as pd
import numpy as np
from dateutil import parser
from datetime import datetime, date, timedelta
import altair as alt
from datetime import date

def _init_form_state():
    st.session_state["t_date"] = date.today()
    st.session_state["t_type"] = "支出"
    st.session_state["t_cat"] = DEFAULT_EXPENSE_CATS[0]
    st.session_state["t_amount"] = 0.0
    st.session_state["t_note"] = ""
    st.session_state["editing_id"] = None

# -----------------------------
# Config
# -----------------------------
st.set_page_config(page_title="記帳系統 · Streamlit + Firebase", page_icon="💰", layout="wide")

API_KEY = st.secrets["FIREBASE_API_KEY"]
AUTH_URL = st.secrets["FIREBASE_AUTH_URL"]          # https://identitytoolkit.googleapis.com/v1
DB_URL   = st.secrets["FIREBASE_DB_URL"].rstrip("/")  # https://xxx...firebaseio.com 或 ...asia-southeast1.firebasedatabase.app

# -----------------------------
# Helpers: Firebase Auth (REST)
# -----------------------------
def firebase_signup(email: str, password: str):
    url = f"{AUTH_URL}/accounts:signUp?key={API_KEY}"
    r = requests.post(url, json={"email": email, "password": password, "returnSecureToken": True})
    r.raise_for_status()
    return r.json()

def firebase_signin(email: str, password: str):
    url = f"{AUTH_URL}/accounts:signInWithPassword?key={API_KEY}"
    r = requests.post(url, json={"email": email, "password": password, "returnSecureToken": True})
    r.raise_for_status()
    return r.json()

def refresh_id_token(refresh_token: str):
    # 可選：刷新 token（此範例通常不必立即用到）
    url = f"https://securetoken.googleapis.com/v1/token?key={API_KEY}"
    r = requests.post(url, data={"grant_type": "refresh_token", "refresh_token": refresh_token})
    r.raise_for_status()
    return r.json()

def firebase_update_profile(id_token: str, display_name: str | None = None,
                            new_password: str | None = None):
    """更新使用者的暱稱與密碼（擇一或同時）。"""
    url = f"{AUTH_URL}/accounts:update?key={API_KEY}"
    payload = {"idToken": id_token, "returnSecureToken": True}
    if display_name is not None:
        payload["displayName"] = display_name
    if new_password:
        payload["password"] = new_password
    r = requests.post(url, json=payload)
    r.raise_for_status()
    return r.json()

# -----------------------------
# Helpers: Realtime Database (REST)
# 路徑結構：/users/{uid}/transactions/{autoid}
# -----------------------------
def user_root(uid): return f"{DB_URL}/users/{uid}"

def create_transaction(uid: str, id_token: str, data: dict):
    url = f"{user_root(uid)}/transactions.json?auth={id_token}"
    r = requests.post(url, json=data)
    r.raise_for_status()
    return r.json()  # returns {"name": "<auto_id>"}

def update_transaction(uid: str, id_token: str, tid: str, data: dict):
    url = f"{user_root(uid)}/transactions/{tid}.json?auth={id_token}"
    r = requests.patch(url, json=data)
    r.raise_for_status()
    return r.json()

def delete_transaction(uid: str, id_token: str, tid: str):
    url = f"{user_root(uid)}/transactions/{tid}.json?auth={id_token}"
    r = requests.delete(url)
    r.raise_for_status()
    return True

def fetch_transactions(uid: str, id_token: str):
    url = f"{user_root(uid)}/transactions.json?auth={id_token}"
    r = requests.get(url)
    r.raise_for_status()
    data = r.json() or {}
    # 轉為 DataFrame
    rows = []
    for tid, item in data.items():
        item = item or {}
        rows.append({
            "id": tid,
            "date": item.get("date"),
            "type": item.get("type"),
            "category": item.get("category"),
            "amount": float(item.get("amount", 0)),
            "note": item.get("note", ""),
            "createdAt": item.get("createdAt"),
            "updatedAt": item.get("updatedAt"),
        })


    base_cols = ["id","date","type","category","amount","note","createdAt","updatedAt"]
    if not rows:
        return pd.DataFrame(columns=base_cols)
    

    df = pd.DataFrame(rows)
    if not df.empty:
        # 確保日期欄位可排序/篩選
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df["createdAt"] = pd.to_datetime(df["createdAt"])
        df["updatedAt"] = pd.to_datetime(df["updatedAt"])
        df = df.sort_values(by=["date", "createdAt"], ascending=[False, False]).reset_index(drop=True)
    return df

# -----------------------------
# UI: Authentication
# -----------------------------
def auth_block():
    st.markdown("## 🔐 登入 / 註冊")
    tab_login, tab_signup = st.tabs(["已有帳號登入", "建立新帳號"])
    with tab_login:
        with st.form("login_form", clear_on_submit=False):
            email = st.text_input("Email", key="login_email")
            pw = st.text_input("密碼", type="password", key="login_pw")
            submitted = st.form_submit_button("登入")
            if submitted:
                try:
                    res = firebase_signin(email, pw)
                    st.session_state["idToken"] = res["idToken"]
                    st.session_state["refreshToken"] = res["refreshToken"]
                    st.session_state["uid"] = res["localId"]
                    st.session_state["email"] = res["email"]
                    st.session_state["displayName"] = res.get("displayName", "")
                    st.session_state["photoUrl"] = res.get("photoUrl", "")  # 雖然目前不使用，但保留不影響
                    st.success("登入成功！")
                    st.rerun()
                except requests.HTTPError as e:
                    msg = e.response.json().get("error", {}).get("message", str(e))
                    st.error(f"登入失敗：{msg}")

    with tab_signup:
        with st.form("signup_form", clear_on_submit=False):
            email = st.text_input("Email", key="signup_email")
            pw1 = st.text_input("密碼", type="password", key="signup_pw1")
            pw2 = st.text_input("確認密碼", type="password", key="signup_pw2")
            submitted = st.form_submit_button("註冊")
            if submitted:
                if pw1 != pw2:
                    st.error("兩次密碼不一致")
                else:
                    try:
                        res = firebase_signup(email, pw1)
                        st.success("註冊成功！請切換到登入頁籤登入。")
                    except requests.HTTPError as e:
                        msg = e.response.json().get("error", {}).get("message", str(e))
                        st.error(f"註冊失敗：{msg}")

# -----------------------------
# UI: App Main
# -----------------------------
DEFAULT_EXPENSE_CATS = ["餐飲", "交通", "娛樂", "居住", "3C/家電", "醫療", "學習", "其他"]
DEFAULT_INCOME_CATS  = ["薪水", "投資/配息", "零用/贊助", "其他"]


def sidebar_user():
    with st.sidebar:
        st.markdown("### 使用者")

        display_name = st.session_state.get("displayName")
        if display_name:
            st.write(f"**{display_name}**")
        st.write(f"📧 {st.session_state.get('email', '')}")

        cols = st.columns(2)
        if cols[0].button("編輯個人資料", use_container_width=True):
            edit_profile_dialog()
        if cols[1].button("登出", use_container_width=True):
            for k in ["idToken", "refreshToken", "uid", "email", "displayName", "photoUrl"]:
                st.session_state.pop(k, None)
            st.success("已登出")
            st.rerun()

        st.divider()

        st.markdown("### 篩選條件")
        today = date.today()
        first_day = today.replace(day=1)
        start = st.date_input("開始日期", value=first_day, key="filter_start")
        end = st.date_input("結束日期", value=today, key="filter_end")
        types = st.multiselect("收/支類型", ["收入", "支出"], default=["收入", "支出"])
        cats = st.text_input("類別過濾（以逗號隔開，可留空）", value="")
        st.session_state["filter_types"] = types
        st.session_state["filter_cats"] = [c.strip() for c in cats.split(",") if c.strip()]
        st.session_state["filter_date_range"] = (start, end)


def transaction_form():
    # ✅ 首次進入先初始化（僅一次）
    if "_form_inited" not in st.session_state:
        _init_form_state()
        st.session_state["_form_inited"] = True

    # ✅ 若有待載入的表單值（例如從列表點「載入到編輯區」），先套用，再清掉旗標
    if st.session_state.get("_pending_form"):
        for k, v in st.session_state["_pending_form"].items():
            st.session_state[k] = v
        st.session_state["_pending_form"] = None

    # ✅ 若要求重置，在建立元件前處理
    if st.session_state.get("_reset_form", False):
        _init_form_state()
        st.session_state["_reset_form"] = False

    
    st.markdown("### 新增 / 編輯交易")
    col1, col2, col3 = st.columns([1.2, 1.2, 2])
    with col1:
        t_date = st.date_input("日期", key="t_date")
        t_type = st.radio("類型", ["支出", "收入"], horizontal=True, key="t_type")
    with col2:
        if t_type == "支出":
            t_cat = st.selectbox("類別", DEFAULT_EXPENSE_CATS, key="t_cat")
        else:
            t_cat = st.selectbox("類別", DEFAULT_INCOME_CATS, key="t_cat")
        t_amount = st.number_input("金額", min_value=0.0, step=5.0, key="t_amount")
    with col3:
        t_note = st.text_input("備註", key="t_note")
        edit_id = st.session_state.get("editing_id", None)
        cols = st.columns(2)
        if cols[0].button("儲存", type="primary"):
            # 直接從 session_state 取值
            save_transaction(
                edit_id,
                st.session_state["t_date"],
                st.session_state["t_type"],
                st.session_state["t_cat"],
                st.session_state["t_amount"],
                st.session_state["t_note"],
            )
        if cols[1].button("清除/取消編輯"):
            clear_form()

def clear_form():
    st.session_state["_reset_form"] = True
    st.toast("已清除/取消編輯")
    st.rerun()

def save_transaction(edit_id, t_date, t_type, t_cat, t_amount, t_note):
    uid = st.session_state["uid"]
    token = st.session_state["idToken"]

    if float(t_amount) == 0:
        st.warning("❌ 無法送出：金額不可為 0。")
        return

    payload = {
        "date": t_date.isoformat(),
        "type": t_type,
        "category": t_cat,
        "amount": float(t_amount),
        "note": t_note,
        "updatedAt": datetime.utcnow().isoformat()
    }
    try:
        if edit_id:
            update_transaction(uid, token, edit_id, payload)
            st.success("已更新交易")
        else:
            payload["createdAt"] = datetime.utcnow().isoformat()
            create_transaction(uid, token, payload)
            st.success("已新增交易")
        st.session_state["data"] = fetch_transactions(uid, token)
        
        # ✅ 交給下一輪 rerun 前初始化（避免當輪修改 widget key）
        st.session_state["_reset_form"] = True
        st.rerun()


    except requests.HTTPError as e:
        st.error(f"儲存失敗：{e.response.text}")

def filtered_df(df: pd.DataFrame):
    if df.empty:
        return df
    start, end = st.session_state["filter_date_range"]
    mask = (df["date"] >= start) & (df["date"] <= end)
    if st.session_state["filter_types"]:
        mask &= df["type"].isin(st.session_state["filter_types"])
    if st.session_state["filter_cats"]:
        mask &= df["category"].isin(st.session_state["filter_cats"])
    return df[mask].copy().reset_index(drop=True)

def summary_and_charts(df: pd.DataFrame):
    st.markdown("### 概覽與圖表")
    if df.empty:
        st.info("目前篩選無資料")
        return
    total_exp = df.loc[df["type"]=="支出", "amount"].sum()
    total_inc = df.loc[df["type"]=="收入", "amount"].sum()
    balance   = total_inc - total_exp

    c1, c2, c3 = st.columns(3)
    c1.metric("本期支出", f"{total_exp:,.0f}")
    c2.metric("本期收入", f"{total_inc:,.0f}")
    c3.metric("本期結餘", f"{balance:,.0f}")

    # 類別彙總
    g = df.groupby(["type","category"], as_index=False)["amount"].sum()

    # 圓餅（支出）
    exp_cat = g[g["type"]=="支出"][["category","amount"]]
    if not exp_cat.empty:
        pie = alt.Chart(exp_cat).mark_arc().encode(
            theta="amount",
            color="category",
            tooltip=["category","amount"]
        ).properties(height=300, width=300, title="支出類別占比")
        st.altair_chart(pie, use_container_width=False)

    # 日/月趨勢（總收支）
    df2 = df.copy()
    df2["ymd"] = pd.to_datetime(df2["date"])
    daily = df2.groupby(["ymd","type"], as_index=False)["amount"].sum()
    line = alt.Chart(daily).mark_line(point=True).encode(
        x="ymd:T",
        y="amount:Q",
        color="type:N",
        tooltip=["ymd","type","amount"]
    ).properties(height=300, title="每日收支趨勢")
    st.altair_chart(line, use_container_width=True)


#table_block
def table_block():
    st.markdown("### 交易列表")

    df = st.session_state.get("data", pd.DataFrame())
    fdf = filtered_df(df)

    # 若有待確認刪除 → 先開原生對話框
    if st.session_state.get("_confirm_delete_tid"):
        confirm_delete_dialog()

    # 無資料時顯示提示
    if fdf.empty:
        st.info("目前無資料可操作")
        return

    # 內部操作仍需 id，但畫面不顯示 id（用無框線 columns 呈現）
    op_df = fdf.reindex(columns=["date", "type", "category", "amount", "note", "id"])

    # 表頭（不顯示 id）
    h1, h2, h3, h4, h5, h6 = st.columns([1.1, 0.8, 1.0, 1.0, 2.0, 1.2])
    h1.markdown("**日期**")
    h2.markdown("**類型**")
    h3.markdown("**類別**")
    h4.markdown("**金額**")
    h5.markdown("**備註**")
    h6.markdown("**操作**")

    # 每列資料 + 編輯/刪除按鈕（無框線、與你下方風格一致）
    for _, row in op_df.iterrows():
        c1, c2, c3, c4, c5, c6 = st.columns([1.1, 0.8, 1.0, 1.0, 2.0, 1.2])
        c1.write(str(row["date"]))
        c2.write(str(row["type"]))
        c3.write(str(row["category"]))
        c4.write(f'{row["amount"]:,.0f}')
        c5.write(str(row["note"]))

        with c6:
            ebtn, dbtn = st.columns(2)
            if ebtn.button("編輯", key=f"edit_{row['id']}"):
                # 載入到上方編輯區（沿用既有流程，內含 st.rerun()）
                load_to_form(row["id"], fdf)
            if dbtn.button("刪除", key=f"del_{row['id']}"):
                # 設定待刪目標並打開原生對話框
                st.session_state["_confirm_delete_tid"] = row["id"]
                confirm_delete_dialog()  # 對話框內按確認會呼叫 delete_by_id()






def load_to_form(tid: str, df: pd.DataFrame):
    if not tid:
        st.warning("請輸入交易 ID")
        return
    row = df[df["id"]==tid]
    if row.empty:
        st.error("找不到該 ID 的交易（可能不在目前篩選範圍）")
        return
    r = row.iloc[0]

    # ✅ 不要直接改 widget 的 key，改放到 _pending_form，下一輪再套用
    st.session_state["_pending_form"] = {
        "t_date": r["date"],
        "t_type": r["type"],
        "t_cat": r["category"],
        "t_amount": float(r["amount"]),
        "t_note": r["note"],
        "editing_id": r["id"],
    }
    st.success("已載入到編輯區")
    st.rerun()


@st.dialog("編輯個人資料")
def edit_profile_dialog():
    uid = st.session_state.get("uid")
    id_token = st.session_state.get("idToken")
    if not uid or not id_token:
        st.error("尚未登入")
        return

    cur_name = st.session_state.get("displayName", "")

    st.markdown("**暱稱**")
    new_name = st.text_input(" ", value=cur_name, key="profile_name_input", label_visibility="collapsed")

    st.markdown("**變更密碼（可留空）**")
    c1, c2 = st.columns(2)
    with c1:
        new_pw = st.text_input("新密碼", type="password", key="profile_new_pw")
    with c2:
        new_pw2 = st.text_input("再次輸入新密碼", type="password", key="profile_new_pw2")

    ok, cancel = st.columns(2)
    if ok.button("儲存變更", type="primary"):
        try:
            pw_to_set = None
            if new_pw or new_pw2:
                if new_pw != new_pw2:
                    st.error("兩次密碼不一致")
                    st.stop()
                pw_to_set = new_pw

            res = firebase_update_profile(id_token, display_name=new_name, new_password=pw_to_set)

            # 同步更新本地暱稱顯示
            st.session_state["displayName"] = new_name

            st.success("已更新個人資料")
            st.rerun()
        except requests.HTTPError as e:
            msg = e.response.json().get("error", {}).get("message", str(e))
            st.error(f"更新失敗：{msg}")

    if cancel.button("取消"):
        st.rerun()


# ✅ 刪除確認對話框（先清旗標，再刪除 → 避免重開）
@st.dialog("確認刪除")
def confirm_delete_dialog():
    del_tid = st.session_state.get("_confirm_delete_tid")
    if not del_tid:
        st.info("沒有要刪除的目標")
        if st.button("關閉"):
            st.rerun()
        return

    st.warning(f"你正要刪除這筆交易，ID = `{del_tid}`。\n刪除後無法復原。", icon="⚠️")
    c1, c2 = st.columns(2)
    if c1.button("✅ 確認刪除", use_container_width=True, key=f"confirm_{del_tid}"):
        # 先清除旗標，避免下一輪又彈出 dialog
        st.session_state["_confirm_delete_tid"] = None
        delete_by_id(del_tid)  # 內含 st.rerun()

    if c2.button("取消", use_container_width=True, key=f"cancel_{del_tid}"):
        st.session_state["_confirm_delete_tid"] = None
        st.rerun()


def delete_by_id(tid: str):
    if not tid:
        st.warning("請輸入交易 ID")
        return
    try:
        delete_transaction(st.session_state["uid"], st.session_state["idToken"], tid)
        st.session_state["data"] = fetch_transactions(st.session_state["uid"], st.session_state["idToken"])
        st.success("已刪除")
        st.rerun()   # ✅ 立刻重繪列表與圖表
    except requests.HTTPError as e:
        st.error(f"刪除失敗：{e.response.text}")

# -----------------------------
# App Entry
# -----------------------------
def main():
    st.title("💰 記帳系統（Streamlit + Firebase）")

    # 未登入 → 顯示 auth
    if "idToken" not in st.session_state or "uid" not in st.session_state:
        auth_block()
        return

    # 已登入：側欄 & 主畫面
    sidebar_user()

    # 取得最新資料
    if "data" not in st.session_state:
        try:
            st.session_state["data"] = fetch_transactions(st.session_state["uid"], st.session_state["idToken"])
        except requests.HTTPError as e:
            st.error(f"讀取資料失敗：{e.response.text}")
            return

    # 表單 + 圖表 + 表格
    with st.container(border=True):
        transaction_form()

    st.divider()
    summary_and_charts(filtered_df(st.session_state["data"]))
    st.divider()
    table_block()

if __name__ == "__main__":
    main()