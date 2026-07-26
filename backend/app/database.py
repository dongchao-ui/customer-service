from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(".")
DATA_DIR = Path(os.getenv("BEAUTY_AGENT_DATA_DIR", "C:/beauty_agent_data"))
DB_PATH = DATA_DIR / "beauty_agent.sqlite3"


def now_iso() -> str:
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [row_to_dict(row) or {} for row in rows]


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  phone TEXT UNIQUE NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  handoff_status TEXT NOT NULL DEFAULT 'none',
  current_intent TEXT,
  source_product_id TEXT,
  source_product_name TEXT,
  source_page TEXT,
  channel TEXT,
  entry TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  sender_type TEXT NOT NULL,
  content TEXT,
  image_url TEXT,
  product_cards_json TEXT,
  metadata_json TEXT,
  created_at TEXT NOT NULL,
  FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS user_profiles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  profile_key TEXT NOT NULL,
  profile_value TEXT NOT NULL,
  confidence REAL DEFAULT 0.8,
  source TEXT DEFAULT 'conversation',
  updated_at TEXT NOT NULL,
  UNIQUE(user_id, profile_key),
  FOREIGN KEY(user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS profile_evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile_id INTEGER NOT NULL,
  message_id INTEGER,
  evidence_text TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY(profile_id) REFERENCES user_profiles(id),
  FOREIGN KEY(message_id) REFERENCES messages(id)
);

CREATE TABLE IF NOT EXISTS products (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  price REAL NOT NULL,
  stock_status TEXT NOT NULL,
  promotion TEXT,
  shades TEXT,
  suitable_skin_types TEXT,
  suitable_skin_tones TEXT,
  finish_or_effect TEXT,
  ingredients TEXT,
  avoid_for TEXT,
  selling_points TEXT,
  image_url TEXT,
  product_url TEXT,
  data_version TEXT NOT NULL DEFAULT 'seed-v1'
);

CREATE TABLE IF NOT EXISTS product_search (
  product_id TEXT PRIMARY KEY,
  content TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS product_search_fts USING fts5(
  product_id UNINDEXED,
  content,
  tokenize='unicode61'
);

CREATE TABLE IF NOT EXISTS knowledge_articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  category TEXT NOT NULL,
  content TEXT NOT NULL,
  risk_level TEXT DEFAULT 'normal',
  data_version TEXT NOT NULL DEFAULT 'seed-v1'
);

CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
  title,
  category,
  content,
  tokenize='unicode61'
);

CREATE TABLE IF NOT EXISTS tool_call_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  tool_name TEXT NOT NULL,
  input_json TEXT,
  output_json TEXT,
  summary TEXT,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS handoff_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL,
  resolved_at TEXT,
  FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS human_replies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS privacy_consents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  consent_type TEXT NOT NULL,
  consent_version TEXT NOT NULL,
  granted INTEGER NOT NULL,
  granted_at TEXT,
  revoked_at TEXT,
  source TEXT,
  FOREIGN KEY(user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS agent_config_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prompt_version TEXT NOT NULL,
  tool_schema_version TEXT NOT NULL,
  rag_version TEXT NOT NULL,
  product_data_version TEXT NOT NULL,
  model_name TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quality_review_records (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  reviewer TEXT,
  score INTEGER,
  issue_type TEXT,
  comment TEXT,
  created_at TEXT NOT NULL,
  FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS session_metrics (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL,
  response_time_ms INTEGER,
  tool_call_count INTEGER DEFAULT 0,
  handoff_triggered INTEGER DEFAULT 0,
  recommended_product_count INTEGER DEFAULT 0,
  product_card_shown INTEGER DEFAULT 0,
  created_at TEXT NOT NULL,
  FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS risk_event_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER,
  event_type TEXT NOT NULL,
  severity TEXT NOT NULL,
  description TEXT NOT NULL,
  related_message_id INTEGER,
  created_at TEXT NOT NULL,
  FOREIGN KEY(session_id) REFERENCES sessions(id),
  FOREIGN KEY(related_message_id) REFERENCES messages(id)
);
"""


PRODUCTS = [
    {
        "id": "FD-001",
        "name": "柔雾持妆粉底液",
        "category": "粉底",
        "price": 239,
        "stock_status": "in_stock",
        "promotion": "限时满299减40，赠迷你粉扑",
        "shades": "01瓷白, 02自然白, 03暖自然",
        "suitable_skin_types": "混油皮, 油皮, 中性皮",
        "suitable_skin_tones": "黄一白, 黄二白, 自然肤色, 暖调",
        "finish_or_effect": "半哑光, 控油, 持妆, 自然遮瑕",
        "ingredients": "烟酰胺, 玻尿酸, 柔焦粉体",
        "avoid_for": "极干皮需要做好保湿打底",
        "selling_points": "通勤不厚重，T区不易脱妆，适合自然干净底妆",
        "image_url": "/static/products/foundation.svg",
        "product_url": "/products/FD-001",
    },
    {
        "id": "FD-002",
        "name": "水润光感粉底霜",
        "category": "粉底",
        "price": 269,
        "stock_status": "in_stock",
        "promotion": "第二件8折",
        "shades": "01亮肤色, 02粉白色, 03自然色",
        "suitable_skin_types": "干皮, 中性皮, 混干皮",
        "suitable_skin_tones": "冷白皮, 黄一白, 自然肤色",
        "finish_or_effect": "奶油肌, 水润, 轻遮瑕, 光泽感",
        "ingredients": "角鲨烷, 神经酰胺, 植物油脂",
        "avoid_for": "大油皮夏季需搭配控油妆前",
        "selling_points": "贴肤不拔干，适合干皮和喜欢光泽妆效的人群",
        "image_url": "/static/products/foundation.svg",
        "product_url": "/products/FD-002",
    },
    {
        "id": "FD-003",
        "name": "清透裸感气垫",
        "category": "粉底",
        "price": 199,
        "stock_status": "low_stock",
        "promotion": "赠替换装半价券",
        "shades": "N01, N02, W02",
        "suitable_skin_types": "中性皮, 混合皮, 干皮",
        "suitable_skin_tones": "黄一白, 黄二白, 冷调, 暖调",
        "finish_or_effect": "清透, 快速上妆, 自然提气色",
        "ingredients": "积雪草提取物, 透明质酸",
        "avoid_for": "重度瑕疵需要叠加遮瑕",
        "selling_points": "适合通勤补妆和新手快速出门",
        "image_url": "/static/products/cushion.svg",
        "product_url": "/products/FD-003",
    },
    {
        "id": "LP-001",
        "name": "柔雾丝绒唇釉 302枫糖玫瑰",
        "category": "口红",
        "price": 129,
        "stock_status": "in_stock",
        "promotion": "两支享9折",
        "shades": "302枫糖玫瑰",
        "suitable_skin_types": "所有肤质",
        "suitable_skin_tones": "黄皮, 暖调, 自然肤色",
        "finish_or_effect": "柔雾, 显白, 通勤, 低饱和",
        "ingredients": "霍霍巴籽油, 维E",
        "avoid_for": "唇部极干建议先薄涂润唇膏",
        "selling_points": "黄皮友好，日常不挑妆，薄涂温柔厚涂更有气色",
        "image_url": "/static/products/lipstick.svg",
        "product_url": "/products/LP-001",
    },
    {
        "id": "LP-002",
        "name": "水光镜面唇蜜 108蜜桃茶",
        "category": "口红",
        "price": 119,
        "stock_status": "in_stock",
        "promotion": "新客赠唇刷",
        "shades": "108蜜桃茶",
        "suitable_skin_types": "所有肤质",
        "suitable_skin_tones": "黄一白, 黄二白, 冷白皮",
        "finish_or_effect": "水光, 减龄, 素颜友好",
        "ingredients": "玻尿酸, 植物角鲨烷",
        "avoid_for": "不喜欢粘杯感的人群",
        "selling_points": "素颜也能提气色，适合约会和淡妆",
        "image_url": "/static/products/lip-gloss.svg",
        "product_url": "/products/LP-002",
    },
    {
        "id": "LP-003",
        "name": "经典缎光口红 901复古红棕",
        "category": "口红",
        "price": 159,
        "stock_status": "in_stock",
        "promotion": "满199赠唇部打底",
        "shades": "901复古红棕",
        "suitable_skin_types": "所有肤质",
        "suitable_skin_tones": "黄皮, 深肤色, 暖调",
        "finish_or_effect": "缎光, 显气场, 显白",
        "ingredients": "山茶花油, 蜂蜡",
        "avoid_for": "非常浅唇色薄涂更日常",
        "selling_points": "秋冬氛围强，适合正式场合和晚间妆容",
        "image_url": "/static/products/lipstick.svg",
        "product_url": "/products/LP-003",
    },
    {
        "id": "SS-001",
        "name": "轻透水感防晒乳 SPF50+",
        "category": "防晒",
        "price": 169,
        "stock_status": "in_stock",
        "promotion": "买正装赠便携装",
        "shades": "50ml",
        "suitable_skin_types": "干皮, 中性皮, 混干皮",
        "suitable_skin_tones": "所有肤色",
        "finish_or_effect": "水润, 不泛白, 日常通勤",
        "ingredients": "烟酰胺, 透明质酸, 复配防晒剂",
        "avoid_for": "对酒精敏感者需先局部测试",
        "selling_points": "轻薄不拔干，适合日常通勤和空调房",
        "image_url": "/static/products/sunscreen.svg",
        "product_url": "/products/SS-001",
    },
    {
        "id": "SS-002",
        "name": "控油清爽防晒凝露 SPF50+",
        "category": "防晒",
        "price": 179,
        "stock_status": "in_stock",
        "promotion": "限时立减20",
        "shades": "45ml",
        "suitable_skin_types": "油皮, 混油皮",
        "suitable_skin_tones": "所有肤色",
        "finish_or_effect": "清爽, 控油, 成膜快",
        "ingredients": "绿茶提取物, 硅石粉体, 复配防晒剂",
        "avoid_for": "极干皮可能需要保湿打底",
        "selling_points": "不容易闷腻，适合夏季和通勤补涂",
        "image_url": "/static/products/sunscreen.svg",
        "product_url": "/products/SS-002",
    },
    {
        "id": "SR-001",
        "name": "舒缓修护精华",
        "category": "精华",
        "price": 299,
        "stock_status": "in_stock",
        "promotion": "满399赠修护面膜",
        "shades": "30ml",
        "suitable_skin_types": "敏感肌, 干皮, 混合皮",
        "suitable_skin_tones": "所有肤色",
        "finish_or_effect": "舒缓, 保湿, 稳定肤况",
        "ingredients": "泛醇, 积雪草, 神经酰胺",
        "avoid_for": "已出现明显过敏反应时建议先咨询专业人士",
        "selling_points": "配方温和，适合换季、干燥或轻微泛红时做基础护理",
        "image_url": "/static/products/serum.svg",
        "product_url": "/products/SR-001",
    },
    {
        "id": "SR-002",
        "name": "透亮焕采精华",
        "category": "精华",
        "price": 329,
        "stock_status": "in_stock",
        "promotion": "套装价更优",
        "shades": "30ml",
        "suitable_skin_types": "中性皮, 混合皮, 油皮",
        "suitable_skin_tones": "暗沉肤色, 黄调肤色",
        "finish_or_effect": "提亮, 改善暗沉, 水润",
        "ingredients": "烟酰胺, 传明酸, 透明质酸",
        "avoid_for": "敏感肌第一次使用建议低频并局部测试",
        "selling_points": "适合想改善熬夜暗沉和肤色不匀的人群",
        "image_url": "/static/products/serum.svg",
        "product_url": "/products/SR-002",
    },
    {
        "id": "PW-001",
        "name": "空气柔焦蜜粉",
        "category": "散粉",
        "price": 149,
        "stock_status": "in_stock",
        "promotion": "赠迷你粉扑",
        "shades": "透明色, 自然色",
        "suitable_skin_types": "油皮, 混油皮, 中性皮",
        "suitable_skin_tones": "所有肤色",
        "finish_or_effect": "控油, 柔焦, 哑光定妆",
        "ingredients": "硅石, 云母, 维E",
        "avoid_for": "极干皮建议少量按压",
        "selling_points": "T区控油表现好，适合底妆后轻扫定妆",
        "image_url": "/static/products/powder.svg",
        "product_url": "/products/PW-001",
    },
    {
        "id": "PW-002",
        "name": "微光定妆散粉",
        "category": "散粉",
        "price": 159,
        "stock_status": "in_stock",
        "promotion": "满259赠化妆刷",
        "shades": "珠光透明色",
        "suitable_skin_types": "干皮, 中性皮, 混干皮",
        "suitable_skin_tones": "冷白皮, 黄一白, 自然肤色",
        "finish_or_effect": "柔光, 轻定妆, 不拔干",
        "ingredients": "珍珠粉体, 透明质酸",
        "avoid_for": "大油皮夏季需要搭配控油产品",
        "selling_points": "妆面更透亮，不容易显粉感",
        "image_url": "/static/products/powder.svg",
        "product_url": "/products/PW-002",
    },
    {
        "id": "CL-001",
        "name": "温和净澈卸妆油",
        "category": "卸妆",
        "price": 139,
        "stock_status": "in_stock",
        "promotion": "买一赠旅行装",
        "shades": "150ml",
        "suitable_skin_types": "干皮, 混合皮, 敏感肌",
        "suitable_skin_tones": "所有肤色",
        "finish_or_effect": "温和卸妆, 乳化快, 不紧绷",
        "ingredients": "霍霍巴油, 角鲨烷, 维E",
        "avoid_for": "对植物油脂敏感者需局部测试",
        "selling_points": "适合日常底妆和防晒卸除，洗后不拔干",
        "image_url": "/static/products/cleanser.svg",
        "product_url": "/products/CL-001",
    },
    {
        "id": "PR-001",
        "name": "柔润校色隔离乳",
        "category": "隔离",
        "price": 159,
        "stock_status": "in_stock",
        "promotion": "搭配粉底立减30",
        "shades": "紫色, 绿色, 自然色",
        "suitable_skin_types": "干皮, 中性皮, 混合皮",
        "suitable_skin_tones": "暗沉肤色, 泛红肤色",
        "finish_or_effect": "修饰肤色, 服帖打底, 自然提亮",
        "ingredients": "泛醇, 透明质酸, 柔焦粉体",
        "avoid_for": "油皮夏季建议少量使用",
        "selling_points": "紫色适合暗沉，绿色适合轻微泛红，妆前更服帖",
        "image_url": "/static/products/primer.svg",
        "product_url": "/products/PR-001",
    },
    {
        "id": "CV-001",
        "name": "三色修饰遮瑕盘",
        "category": "遮瑕",
        "price": 129,
        "stock_status": "in_stock",
        "promotion": "满199赠遮瑕刷",
        "shades": "浅肤色, 自然色, 蜜桃色",
        "suitable_skin_types": "所有肤质",
        "suitable_skin_tones": "黄一白, 黄二白, 自然肤色",
        "finish_or_effect": "遮黑眼圈, 遮痘印, 局部修饰",
        "ingredients": "维E, 蜂蜡, 柔焦粉体",
        "avoid_for": "眼下干纹明显时需做好保湿",
        "selling_points": "蜜桃色修饰黑眼圈，肤色格适合痘印和斑点",
        "image_url": "/static/products/concealer.svg",
        "product_url": "/products/CV-001",
    },
    {
        "id": "SET-001",
        "name": "通勤底妆三件套",
        "category": "套装",
        "price": 499,
        "stock_status": "in_stock",
        "promotion": "套装省88，赠化妆包",
        "shades": "粉底02自然白, 透明蜜粉, 妆前自然色",
        "suitable_skin_types": "混油皮, 中性皮",
        "suitable_skin_tones": "黄一白, 黄二白, 自然肤色",
        "finish_or_effect": "通勤, 持妆, 自然干净",
        "ingredients": "柔焦粉体, 透明质酸, 泛醇",
        "avoid_for": "极干皮建议换水润粉底组合",
        "selling_points": "一套完成妆前、底妆、定妆，适合新手和通勤党",
        "image_url": "/static/products/set.svg",
        "product_url": "/products/SET-001",
    },
]


FAQS = [
    {
        "title": "混油皮如何选择粉底",
        "category": "底妆",
        "content": "混油皮通常T区出油、脸颊相对稳定，底妆建议优先选择半哑光、控油持妆但不厚重的粉底。上妆前T区可用控油妆前，脸颊做好保湿。",
        "risk_level": "normal",
    },
    {
        "title": "黄二白粉底色号怎么选",
        "category": "色号",
        "content": "黄二白一般更适合自然白或暖自然色号，避免过粉或过白导致脸和脖子色差明显。通勤妆建议优先选贴近脖子的自然色。",
        "risk_level": "normal",
    },
    {
        "title": "敏感肌选护肤品注意事项",
        "category": "敏感肌",
        "content": "敏感肌选品建议优先考虑配方精简、舒缓保湿、屏障护理方向。第一次使用应先做局部测试，不建议同时叠加多个高活性产品。",
        "risk_level": "high",
    },
    {
        "title": "防晒怎么补涂",
        "category": "防晒",
        "content": "日常通勤可根据出汗、户外时长和妆面情况补涂。带妆时可选择防晒喷雾或气垫类补涂，但防晒喷雾不要近距离直接吸入。",
        "risk_level": "normal",
    },
    {
        "title": "口红色号怎么按肤色选",
        "category": "口红",
        "content": "黄皮和暖调肤色通常更适合豆沙、枫糖、红棕、蜜桃茶等色系。冷白皮可尝试玫粉、浆果、正红。日常通勤建议选择低饱和色。",
        "risk_level": "normal",
    },
    {
        "title": "遮瑕和粉底的顺序",
        "category": "底妆",
        "content": "一般建议先粉底统一肤色，再局部遮瑕，避免遮瑕面积过大显厚重。黑眼圈可使用蜜桃色修饰，再叠加少量肤色遮瑕。",
        "risk_level": "normal",
    },
]


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
        product_count = conn.execute("SELECT COUNT(*) AS count FROM products").fetchone()["count"]
        if product_count == 0:
            seed_products(conn)
            seed_knowledge(conn)
            conn.execute(
                """
                INSERT INTO agent_config_versions (
                  prompt_version, tool_schema_version, rag_version,
                  product_data_version, model_name, enabled, created_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                ("prompt-v1", "tools-v1", "sqlite-fts-v1", "seed-v1", os.getenv("DEEPSEEK_MODEL", "deepseek-chat"), now_iso()),
            )


def seed_products(conn: sqlite3.Connection) -> None:
    for item in PRODUCTS:
        conn.execute(
            """
            INSERT INTO products (
              id, name, category, price, stock_status, promotion, shades,
              suitable_skin_types, suitable_skin_tones, finish_or_effect,
              ingredients, avoid_for, selling_points, image_url, product_url
            ) VALUES (
              :id, :name, :category, :price, :stock_status, :promotion, :shades,
              :suitable_skin_types, :suitable_skin_tones, :finish_or_effect,
              :ingredients, :avoid_for, :selling_points, :image_url, :product_url
            )
            """,
            item,
        )
        content = " ".join(str(item.get(key, "")) for key in item.keys())
        conn.execute(
            "INSERT INTO product_search (product_id, content) VALUES (?, ?)",
            (item["id"], content),
        )
        conn.execute(
            "INSERT INTO product_search_fts (product_id, content) VALUES (?, ?)",
            (item["id"], content),
        )


def seed_knowledge(conn: sqlite3.Connection) -> None:
    for item in FAQS:
        cursor = conn.execute(
            """
            INSERT INTO knowledge_articles (title, category, content, risk_level)
            VALUES (:title, :category, :content, :risk_level)
            """,
            item,
        )
        conn.execute(
            "INSERT INTO knowledge_fts (rowid, title, category, content) VALUES (?, ?, ?, ?)",
            (cursor.lastrowid, item["title"], item["category"], item["content"]),
        )
