import os
import pdfplumber
import pandas as pd
import io
from flask import Flask, render_template, request, jsonify, send_file, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

if not os.path.exists('uploads'): os.makedirs('uploads')

db = SQLAlchemy(app)

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    dispatch_date = db.Column(db.String(20))
    order_no = db.Column(db.String(50))
    customer_name = db.Column(db.String(200))
    address = db.Column(db.Text)
    items_summary = db.Column(db.Text)
    warehouse = db.Column(db.String(50), default="Chưa chọn")
    delivery_type = db.Column(db.String(50), default="Chưa chọn")
    status = db.Column(db.String(50), default="Chờ xử lý")
    notes = db.Column(db.Text, default="")
    pdf_file = db.Column(db.String(200))

with app.app_context():
    db.create_all()

def extract_pdf_data(filepath):
    res = {"order_no": "Không rõ", "customer": "Không rõ", "address": "Không rõ", "items": ""}
    with pdfplumber.open(filepath) as pdf:
        page = pdf.pages[0]
        text = page.extract_text()
        lines = text.split('\n')
        is_party_b = False
        for line in lines:
            if "Số/No. :" in line: res["order_no"] = line.split(":")[-1].strip()
            if "BÊN B" in line: is_party_b = True
            if is_party_b:
                if "Tên công ty" in line: res["customer"] = line.split(":")[-1].strip()
                if "Địa chỉ" in line: res["address"] = line.split(":")[-1].strip()
        
        table = page.extract_table()
        if table:
            summary = {}
            for r in table:
                if r[1] and r[1] not in ["Mã hàng", "Code No"] and r[3] not in ["Quy cách", "Packing", "Packing/"]:
                    unit = r[3].strip() if r[3] else "Khác"
                    try:
                        sl_raw = str(r[4]).split()[0]
                        sl = int(''.join(filter(str.isdigit, sl_raw)))
                    except: sl = 0
                    if sl > 0:
                        summary[unit] = summary.get(unit, 0) + sl
            res["items"] = ", ".join([f"{v} CHAI {k}" for k, v in summary.items()])
    return res

@app.route('/')
def home():
    orders = Order.query.order_by(Order.id.desc()).all()
    return render_template('index.html', orders=orders)

@app.route('/upload', methods=['POST'])
def upload():
    files = request.files.getlist('file')
    today = datetime.now().strftime("%d/%m/%Y")
    for file in files:
        if file.filename:
            path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
            file.save(path)
            info = extract_pdf_data(path)
            new_order = Order(dispatch_date=today, order_no=info['order_no'], customer_name=info['customer'], 
                              address=info['address'], items_summary=info['items'], pdf_file=file.filename)
            db.session.add(new_order)
    db.session.commit()
    return jsonify({"status": "ok"})

@app.route('/update', methods=['POST'])
def update():
    data = request.json
    item = Order.query.get(data['id'])
    if 'date' in data: item.dispatch_date = data['date']
    if 'warehouse' in data: item.warehouse = data['warehouse']
    if 'delivery' in data: item.delivery_type = data['delivery']
    if 'status' in data: item.status = data['status']
    if 'notes' in data: item.notes = data['notes']
    db.session.commit()
    return "ok"

@app.route('/delete/<int:id>', methods=['POST'])
def delete_order(id):
    order = Order.query.get(id)
    if order:
        try: os.remove(os.path.join(app.config['UPLOAD_FOLDER'], order.pdf_file))
        except: pass
        db.session.delete(order)
        db.session.commit()
    return "ok"

@app.route('/export')
def export_excel():
    orders = Order.query.order_by(Order.id.desc()).all()
    data = [{"STT": i+1, "Ngày ĐP": o.dispatch_date, "Kho": o.warehouse, "Số Đơn": o.order_no, "Khách": o.customer_name, "Địa Chỉ": o.address, "Tổng Hàng": o.items_summary, "Vận Chuyển": o.delivery_type, "Trạng Thái": o.status, "Ghi Chú": o.notes} for i, o in enumerate(orders)]
    df = pd.DataFrame(data)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name=f"Bao_cao_{datetime.now().strftime('%d%m%Y')}.xlsx")

@app.route('/uploads/<f>')
def serve_pdf(f):
    return send_from_directory(app.config['UPLOAD_FOLDER'], f)

if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)