import psycopg2


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "ai_analyst",
    "user": "postgres",
    "password": "user",
}


try:
    connection = psycopg2.connect(**DB_CONFIG)

    print("✅ Database connection successful!")

    cursor = connection.cursor()

    cursor.execute("SELECT COUNT(*) FROM customers;")
    customer_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM orders;")
    order_count = cursor.fetchone()[0]

    print(f"Customers: {customer_count}")
    print(f"Orders: {order_count}")

    cursor.close()
    connection.close()

except Exception as error:
    print("❌ Database connection failed!")
    print(error)