import sqlite3

con = sqlite3.connect("relay.db")

rows = con.execute(
    """
    SELECT id, title, category
    FROM knowledge_entry
    """
).fetchall()

print(rows)

con.close()