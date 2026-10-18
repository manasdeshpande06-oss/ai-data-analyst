import random
from datetime import datetime, timedelta

from faker import Faker
import psycopg2


fake = Faker("en_IN")
random.seed(42)

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "ai_analyst",
    "user": "postgres",
    "password": "user",
}


def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def random_date(start_date, end_date):
    days = (end_date - start_date).days
    return start_date + timedelta(days=random.randint(0, days))


def seed_database():
    conn = get_connection()
    cursor = conn.cursor()

    print("Seeding database...")

    # -----------------------------------------
    # 1. Categories
    # -----------------------------------------

    categories = [
        ("Electronics", "Electronic devices and accessories"),
        ("Furniture", "Home and office furniture"),
        ("Clothing", "Men's and women's clothing"),
        ("Books", "Books and educational material"),
        ("Sports", "Sports and fitness products"),
        ("Beauty", "Beauty and personal care"),
        ("Home Appliances", "Appliances for home use"),
        ("Toys", "Toys and games"),
        ("Groceries", "Food and household groceries"),
        ("Automotive", "Automotive accessories"),
    ]

    category_ids = []

    for name, description in categories:
        cursor.execute(
            """
            INSERT INTO categories (category_name, description)
            VALUES (%s, %s)
            RETURNING category_id
            """,
            (name, description),
        )

        category_ids.append(cursor.fetchone()[0])

    print(f"Inserted {len(category_ids)} categories")

    # -----------------------------------------
    # 2. Sellers
    # -----------------------------------------

    seller_ids = []

    for _ in range(15):
        cursor.execute(
            """
            INSERT INTO sellers
            (seller_name, city, state, rating, joined_date)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING seller_id
            """,
            (
                fake.company(),
                fake.city(),
                fake.state(),
                round(random.uniform(3.2, 5.0), 2),
                random_date(
                    datetime(2021, 1, 1).date(),
                    datetime(2024, 12, 31).date(),
                ),
            ),
        )

        seller_ids.append(cursor.fetchone()[0])

    print(f"Inserted {len(seller_ids)} sellers")

    # -----------------------------------------
    # 3. Customers
    # -----------------------------------------

    customer_ids = []

    for _ in range(200):
        cursor.execute(
            """
            INSERT INTO customers
            (first_name, last_name, email, city, state, country, signup_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING customer_id
            """,
            (
                fake.first_name(),
                fake.last_name(),
                fake.unique.email(),
                fake.city(),
                fake.state(),
                "India",
                random_date(
                    datetime(2021, 1, 1).date(),
                    datetime(2025, 12, 31).date(),
                ),
            ),
        )

        customer_ids.append(cursor.fetchone()[0])

    print(f"Inserted {len(customer_ids)} customers")

    # -----------------------------------------
    # 4. Products
    # -----------------------------------------

    product_ids = []

    product_prefixes = [
        "Premium",
        "Classic",
        "Smart",
        "Eco",
        "Pro",
        "Essential",
        "Advanced",
        "Ultra",
    ]

    for _ in range(120):
        category_id = random.choice(category_ids)
        seller_id = random.choice(seller_ids)

        cost_price = round(random.uniform(200, 20000), 2)
        price = round(cost_price * random.uniform(1.15, 2.2), 2)

        product_name = (
            f"{random.choice(product_prefixes)} "
            f"{fake.word().capitalize()} "
            f"{fake.word().capitalize()}"
        )

        cursor.execute(
            """
            INSERT INTO products
            (
                product_name,
                category_id,
                seller_id,
                price,
                cost_price,
                stock_quantity,
                created_date
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING product_id
            """,
            (
                product_name,
                category_id,
                seller_id,
                price,
                cost_price,
                random.randint(0, 500),
                random_date(
                    datetime(2021, 1, 1).date(),
                    datetime(2025, 12, 31).date(),
                ),
            ),
        )

        product_ids.append(cursor.fetchone()[0])

    print(f"Inserted {len(product_ids)} products")

    # -----------------------------------------
    # 5. Discounts
    # -----------------------------------------

    for product_id in random.sample(product_ids, 70):
        start = random_date(
            datetime(2024, 1, 1).date(),
            datetime(2025, 10, 1).date(),
        )

        end = start + timedelta(days=random.randint(7, 45))

        cursor.execute(
            """
            INSERT INTO discounts
            (
                product_id,
                discount_percentage,
                start_date,
                end_date
            )
            VALUES (%s, %s, %s, %s)
            """,
            (
                product_id,
                random.choice([5, 10, 15, 20, 25, 30]),
                start,
                end,
            ),
        )

    print("Inserted discounts")

    # -----------------------------------------
    # 6. Orders + Order Items
    # -----------------------------------------

    order_ids = []
    order_item_records = []

    order_statuses = [
        "Delivered",
        "Delivered",
        "Delivered",
        "Shipped",
        "Processing",
        "Cancelled",
    ]

    for _ in range(1000):
        customer_id = random.choice(customer_ids)

        order_date = random_date(
            datetime(2023, 1, 1),
            datetime(2025, 12, 31),
        )

        status = random.choice(order_statuses)

        cursor.execute(
            """
            INSERT INTO orders
            (
                customer_id,
                order_date,
                status,
                shipping_city,
                shipping_state
            )
            VALUES (%s, %s, %s, %s, %s)
            RETURNING order_id
            """,
            (
                customer_id,
                order_date,
                status,
                fake.city(),
                fake.state(),
            ),
        )

        order_id = cursor.fetchone()[0]
        order_ids.append(order_id)

        # Each order contains 1–5 products
        selected_products = random.sample(
            product_ids,
            random.randint(1, 5),
        )

        for product_id in selected_products:

            cursor.execute(
                """
                SELECT price
                FROM products
                WHERE product_id = %s
                """,
                (product_id,),
            )

            unit_price = cursor.fetchone()[0]

            quantity = random.randint(1, 5)

            discount_amount = round(
                float(unit_price)
                * quantity
                * random.choice([0, 0, 0, 0.05, 0.10, 0.15]),
                2,
            )

            cursor.execute(
                """
                INSERT INTO order_items
                (
                    order_id,
                    product_id,
                    quantity,
                    unit_price,
                    discount_amount
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    order_id,
                    product_id,
                    quantity,
                    unit_price,
                    discount_amount,
                ),
            )

    print("Inserted orders and order items")

    # -----------------------------------------
    # 7. Payments
    # -----------------------------------------

    payment_methods = [
        "UPI",
        "Credit Card",
        "Debit Card",
        "Net Banking",
        "Cash on Delivery",
    ]

    for order_id in order_ids:

        cursor.execute(
            """
            SELECT
                COALESCE(
                    SUM(quantity * unit_price - discount_amount),
                    0
                )
            FROM order_items
            WHERE order_id = %s
            """,
            (order_id,),
        )

        amount = cursor.fetchone()[0]

        cursor.execute(
            """
            SELECT order_date, status
            FROM orders
            WHERE order_id = %s
            """,
            (order_id,),
        )

        order_date, order_status = cursor.fetchone()

        payment_status = (
            "Failed"
            if order_status == "Cancelled"
            and random.random() < 0.3
            else "Completed"
        )

        cursor.execute(
            """
            INSERT INTO payments
            (
                order_id,
                payment_date,
                payment_method,
                amount,
                payment_status
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                order_id,
                order_date,
                random.choice(payment_methods),
                amount,
                payment_status,
            ),
        )

    print("Inserted payments")

    # -----------------------------------------
    # 8. Shipments
    # -----------------------------------------

    couriers = [
        "Delhivery",
        "Blue Dart",
        "Ecom Express",
        "DTDC",
        "XpressBees",
    ]

    for order_id in order_ids:

        cursor.execute(
            """
            SELECT order_date, status
            FROM orders
            WHERE order_id = %s
            """,
            (order_id,),
        )

        order_date, status = cursor.fetchone()

        if status == "Cancelled":
            continue

        shipped_date = order_date + timedelta(
            days=random.randint(1, 4)
        )

        delivered_date = None

        delivery_status = random.choice(
            ["Delivered", "Delivered", "Delivered", "In Transit"]
        )

        if delivery_status == "Delivered":
            delivered_date = shipped_date + timedelta(
                days=random.randint(1, 8)
            )

        cursor.execute(
            """
            INSERT INTO shipments
            (
                order_id,
                shipped_date,
                delivered_date,
                courier,
                shipping_cost,
                delivery_status
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                order_id,
                shipped_date.date(),
                delivered_date.date() if delivered_date else None,
                random.choice(couriers),
                round(random.uniform(40, 500), 2),
                delivery_status,
            ),
        )

    print("Inserted shipments")

    # -----------------------------------------
    # 9. Returns
    # -----------------------------------------

    return_reasons = [
        "Damaged",
        "Wrong Product",
        "Changed Mind",
        "Poor Quality",
        "Size Issue",
        "Late Delivery",
    ]

    cursor.execute(
        """
        SELECT order_id, product_id, unit_price, quantity
        FROM order_items
        """
    )

    order_items = cursor.fetchall()

    # Around 8% of order items are returned
    return_count = int(len(order_items) * 0.08)

    for order_id, product_id, unit_price, quantity in random.sample(
        order_items,
        return_count,
    ):

        cursor.execute(
            """
            SELECT order_date
            FROM orders
            WHERE order_id = %s
            """,
            (order_id,),
        )

        order_date = cursor.fetchone()[0]

        return_date = order_date.date() + timedelta(
            days=random.randint(3, 30)
        )

        refund_amount = round(
            float(unit_price) * quantity * random.uniform(0.5, 1),
            2,
        )

        cursor.execute(
            """
            INSERT INTO returns
            (
                order_id,
                product_id,
                return_date,
                reason,
                refund_amount,
                return_status
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                order_id,
                product_id,
                return_date,
                random.choice(return_reasons),
                refund_amount,
                random.choice(
                    ["Approved", "Approved", "Processed", "Rejected"]
                ),
            ),
        )

    print("Inserted returns")

    # -----------------------------------------
    # 10. Reviews
    # -----------------------------------------

    review_count = 600

    for _ in range(review_count):

        customer_id = random.choice(customer_ids)
        product_id = random.choice(product_ids)

        rating = random.choices(
            [1, 2, 3, 4, 5],
            weights=[3, 5, 12, 30, 50],
        )[0]

        review_texts = {
            1: "Very disappointed with the product.",
            2: "The product could be better.",
            3: "Average product for the price.",
            4: "Good product and satisfied overall.",
            5: "Excellent product. Highly recommended.",
        }

        cursor.execute(
            """
            INSERT INTO reviews
            (
                customer_id,
                product_id,
                rating,
                review_text,
                review_date
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                customer_id,
                product_id,
                rating,
                review_texts[rating],
                random_date(
                    datetime(2023, 1, 1).date(),
                    datetime(2025, 12, 31).date(),
                ),
            ),
        )

    print("Inserted reviews")

    conn.commit()

    cursor.close()
    conn.close()

    print("\nDatabase seeding completed successfully!")


if __name__ == "__main__":
    seed_database()