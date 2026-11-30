import sqlite3

def run_sql(sql,db_path):

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(sql)
    rows=cursor.fetchall()
    columns=[cols[0] for cols in cursor.description]
    return columns,rows
def rows_to_columns(rows,columns):
    columns_data={}
    for i,col in enumerate(columns):
        columns_data[col]=[row[i] for row in rows]
    return columns_data

