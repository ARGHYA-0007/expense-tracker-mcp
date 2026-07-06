from fastmcp import FastMCP
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "expenses.db")
CATEGORIES_PATH = os.path.join(os.path.dirname(__file__), "categories.json")
mcp = FastMCP("ExpenseTracker")

def init_db():
    with sqlite3.connect(DB_PATH) as c:
        c.execute('''
    CREATE TABLE IF NOT EXISTS expenses(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    amount REAL NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT DEFAULT '',
    note TEXT DEFAULT ''
                   )'''
        )
        c.execute('''
    CREATE TABLE IF NOT EXISTS balance(
    id INTEGER PRIMARY KEY CHECK (id = 1),
    amount REAL NOT NULL
    )'''
        )
        # ensure a single balance row exists, starting at 0
        c.execute('INSERT OR IGNORE INTO balance(id, amount) VALUES (1, 0)')

init_db()

def _adjust_balance(delta: float):
    with sqlite3.connect(DB_PATH) as c:
        c.execute('UPDATE balance SET amount = amount + ? WHERE id = 1', (delta,))

@mcp.tool
def add_expense(date: str, amount: float, category: str, subcategory: str = "", note: str = ""):
    '''add a new expense entry to the database and deduct it from balance'''
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            'INSERT INTO expenses(date,amount,category,subcategory,note) VALUES(?,?,?,?,?)',
            (date, amount, category, subcategory, note)
        )
        expense_id = cur.lastrowid
    _adjust_balance(-amount)
    return {'status': 'ok', 'id': expense_id}

@mcp.tool()
def list_expenses(start_date, end_date):
    '''List expense entries within an inclusive date range.'''
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
        """SELECT id, date, amount, category, subcategory, note
        FROM expenses
        WHERE date BETWEEN ? AND ?
        ORDER BY id ASC""",
        (start_date, end_date)
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

@mcp.tool()
def summarize(start_date, end_date, category=None):
    '''Summarize expenses by category within an inclusive date range.'''
    with sqlite3.connect(DB_PATH) as c:
        query = (
            """
            SELECT category, SUM(amount) AS total_amount
            FROM expenses
            WHERE date BETWEEN ? AND ?
            """
        )
        params = [start_date, end_date]
        if category:
            query += " AND category = ?"
            params.append(category)
        query += " GROUP BY category ORDER BY category ASC"
        cur = c.execute(query, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

@mcp.tool()
def delete_expense(expense_id: int):
    '''Delete an expense entry by its id, and add the amount back to balance.'''
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute('SELECT amount FROM expenses WHERE id = ?', (expense_id,))
        row = cur.fetchone()
        if row is None:
            return {'status': 'error', 'message': f'No expense found with id {expense_id}'}
        amount = row[0]
        c.execute('DELETE FROM expenses WHERE id = ?', (expense_id,))
    _adjust_balance(amount)  # refund it since the expense no longer happened
    return {'status': 'ok', 'deleted_id': expense_id, 'refunded_amount': amount}

@mcp.tool()
def update_expense(expense_id: int, date: str = None, amount: float = None,
                    category: str = None, subcategory: str = None, note: str = None):
    '''Update any field(s) of an existing expense entry by id. Only provided fields are changed.
    If amount changes, the balance is adjusted by the difference.'''
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute('SELECT date, amount, category, subcategory, note FROM expenses WHERE id = ?', (expense_id,))
        row = cur.fetchone()
        if row is None:
            return {'status': 'error', 'message': f'No expense found with id {expense_id}'}

        old_date, old_amount, old_category, old_subcategory, old_note = row
        new_date = date if date is not None else old_date
        new_amount = amount if amount is not None else old_amount
        new_category = category if category is not None else old_category
        new_subcategory = subcategory if subcategory is not None else old_subcategory
        new_note = note if note is not None else old_note

        c.execute(
            'UPDATE expenses SET date=?, amount=?, category=?, subcategory=?, note=? WHERE id=?',
            (new_date, new_amount, new_category, new_subcategory, new_note, expense_id)
        )

    if amount is not None and amount != old_amount:
        _adjust_balance(old_amount - new_amount)  # add back old, deduct new

    return {'status': 'ok', 'id': expense_id, 'updated_fields': {
        'date': new_date, 'amount': new_amount, 'category': new_category,
        'subcategory': new_subcategory, 'note': new_note
    }}

@mcp.tool()
def get_balance():
    '''Get the current bank balance.'''
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute('SELECT amount FROM balance WHERE id = 1')
        return {'balance': cur.fetchone()[0]}

@mcp.tool()
def set_balance(amount: float):
    '''Set the bank balance to an exact value (e.g. initial setup or correction).'''
    with sqlite3.connect(DB_PATH) as c:
        c.execute('UPDATE balance SET amount = ? WHERE id = 1', (amount,))
    return {'status': 'ok', 'balance': amount}

@mcp.tool()
def add_income(amount: float, note: str = ""):
    '''Add income (e.g. salary) to the balance.'''
    _adjust_balance(amount)
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute('SELECT amount FROM balance WHERE id = 1')
        new_balance = cur.fetchone()[0]
    return {'status': 'ok', 'added': amount, 'note': note, 'balance': new_balance}

@mcp.resource("expense://categories", mime_type="application/json")
def categories():
    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return f.read()

if __name__ == '__main__':
    mcp.run()
