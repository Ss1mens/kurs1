import json
import sqlite3
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "warehouse.db"


def db_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    with db_connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                article TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
                price REAL NOT NULL DEFAULT 0 CHECK (price >= 0),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                operation TEXT NOT NULL CHECK (operation IN ('Приход', 'Расход')),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
            );
            """
        )


class WarehouseHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {format % args}")

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/api/products":
            with db_connection() as db:
                products = db.execute(
                    "SELECT * FROM products ORDER BY id DESC"
                ).fetchall()
            self.send_json([dict(row) for row in products])
            return

        if path == "/api/movements":
            with db_connection() as db:
                movements = db.execute(
                    """
                    SELECT movements.*, products.name AS product_name,
                           products.article AS product_article
                    FROM movements
                    JOIN products ON products.id = movements.product_id
                    ORDER BY movements.id DESC
                    LIMIT 100
                    """
                ).fetchall()
            self.send_json([dict(row) for row in movements])
            return

        if path == "/api/summary":
            with db_connection() as db:
                summary = db.execute(
                    """
                    SELECT COUNT(*) AS product_count,
                           COALESCE(SUM(quantity), 0) AS total_quantity,
                           COALESCE(SUM(quantity * price), 0) AS total_value,
                           COALESCE(SUM(CASE WHEN quantity <= 5 THEN 1 ELSE 0 END), 0)
                               AS low_stock
                    FROM products
                    """
                ).fetchone()
            self.send_json(dict(summary))
            return

        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.read_json()

            if path == "/api/products":
                self.create_product(data)
                return

            if path == "/api/movements":
                self.create_movement(data)
                return

            self.send_json({"error": "Маршрут не найден"}, 404)
        except json.JSONDecodeError:
            self.send_json({"error": "Некорректные данные"}, 400)
        except (ValueError, KeyError) as error:
            self.send_json({"error": str(error)}, 400)
        except sqlite3.IntegrityError as error:
            message = (
                "Товар с таким артикулом уже существует"
                if "products.article" in str(error)
                else "Не удалось сохранить данные"
            )
            self.send_json({"error": message}, 400)

    def do_DELETE(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/products/"):
            self.send_json({"error": "Маршрут не найден"}, 404)
            return

        try:
            product_id = int(path.rsplit("/", 1)[-1])
        except ValueError:
            self.send_json({"error": "Некорректный номер товара"}, 400)
            return

        with db_connection() as db:
            cursor = db.execute("DELETE FROM products WHERE id = ?", (product_id,))
        if cursor.rowcount == 0:
            self.send_json({"error": "Товар не найден"}, 404)
        else:
            self.send_json({"message": "Товар удален"})

    def create_product(self, data):
        name = str(data["name"]).strip()
        article = str(data["article"]).strip()
        category = str(data.get("category", "Без категории")).strip()
        quantity = int(data.get("quantity", 0))
        price = float(data.get("price", 0))

        if not name or not article or not category:
            raise ValueError("Заполните обязательные поля")
        if quantity < 0 or price < 0:
            raise ValueError("Количество и цена не могут быть отрицательными")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with db_connection() as db:
            cursor = db.execute(
                """
                INSERT INTO products (name, article, category, quantity, price, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, article, category, quantity, price, now),
            )
            product_id = cursor.lastrowid
            if quantity > 0:
                db.execute(
                    """
                    INSERT INTO movements
                        (product_id, operation, quantity, comment, created_at)
                    VALUES (?, 'Приход', ?, 'Начальный остаток', ?)
                    """,
                    (product_id, quantity, now),
                )

        self.send_json({"id": product_id, "message": "Товар добавлен"}, 201)

    def create_movement(self, data):
        product_id = int(data["product_id"])
        operation = str(data["operation"])
        quantity = int(data["quantity"])
        comment = str(data.get("comment", "")).strip()

        if operation not in ("Приход", "Расход"):
            raise ValueError("Выберите тип операции")
        if quantity <= 0:
            raise ValueError("Количество должно быть больше нуля")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with db_connection() as db:
            product = db.execute(
                "SELECT quantity FROM products WHERE id = ?", (product_id,)
            ).fetchone()
            if product is None:
                raise ValueError("Товар не найден")

            new_quantity = (
                product["quantity"] + quantity
                if operation == "Приход"
                else product["quantity"] - quantity
            )
            if new_quantity < 0:
                raise ValueError("На складе недостаточно товара")

            db.execute(
                "UPDATE products SET quantity = ? WHERE id = ?",
                (new_quantity, product_id),
            )
            db.execute(
                """
                INSERT INTO movements
                    (product_id, operation, quantity, comment, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (product_id, operation, quantity, comment, now),
            )

        self.send_json({"message": "Операция сохранена"}, 201)


if __name__ == "__main__":
    init_db()
    address = ("127.0.0.1", 8000)
    print(f"Склад запущен: http://{address[0]}:{address[1]}")
    print("Для остановки нажмите Ctrl+C")
    ThreadingHTTPServer(address, WarehouseHandler).serve_forever()
