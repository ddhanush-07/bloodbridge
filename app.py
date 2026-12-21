from datetime import datetime, timezone, timedelta
import uuid
import os
from flask import session, Flask, render_template, request, redirect, url_for, flash
import boto3

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "bloodbridge-super-secret-2026")  # Required for flash alert messages

# AWS Configuration (Mumbai)
REGION = 'ap-south-1'
SNS_TOPIC_ARN = 'arn:aws:sns:ap-south-1:186553129618:BloodBridge-Critical-Alerts'

dynamodb = boto3.resource('dynamodb', region_name=REGION)
inventory_table = dynamodb.Table('BloodInventory')
requests_table = dynamodb.Table('BloodRequests')
sns_client = boto3.client('sns', region_name=REGION)


from functools import wraps

ADMIN_USERNAME = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASS", "bloodbridge123")

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("admin_logged_in"):
            flash("Please log in as Admin to perform this action.", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return decorated

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['admin_logged_in'] = True
            flash('Logged in as Admin.', 'success')
            next_page = request.args.get('next')
            return redirect(next_page if next_page else url_for('index'))
        flash('Invalid username or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('admin_logged_in', None)
    flash('Logged out successfully.', 'info')
    return redirect(url_for('index'))

@app.route('/')
def index():
    inventory = inventory_table.scan().get('Items', [])
    requests_list = requests_table.scan().get('Items', [])

    # Sort inventory by blood group, then bank name
    inventory.sort(key=lambda x: (x.get('blood_group', ''), x.get('bank_id', '')))

    # Sort requests: Pending first, then Critical -> Urgent -> Normal
    urgency_rank = {'Critical': 0, 'Urgent': 1, 'Normal': 2}
    requests_list.sort(key=lambda x: (
        0 if x.get('status') == 'Pending' else 1,
        urgency_rank.get(x.get('urgency', 'Normal'), 3)
    ))

    # Check live stock availability for each pending request
    for req in requests_list:
        if req.get('status') == 'Pending':
            needed_group = req.get('blood_group')
            needed_units = int(req.get('units', 0))
            matching_banks = [
                item for item in inventory
                if item.get('blood_group') == needed_group and int(item.get('units', 0)) >= needed_units
            ]
            # Pick the bank with the highest stock first
            matching_banks.sort(key=lambda x: int(x.get('units', 0)), reverse=True)
            req['can_fulfill'] = len(matching_banks) > 0
            req['matched_bank'] = matching_banks[0]['bank_id'] if matching_banks else None
        else:
            req['can_fulfill'] = False
            req['matched_bank'] = req.get('fulfilled_by')

    # Dashboard stats
    total_units = sum(int(item.get('units', 0)) for item in inventory)
    total_banks = len(set(item.get('bank_id', '') for item in inventory))
    pending_requests = sum(1 for r in requests_list if r.get('status') == 'Pending')
    critical_alerts = sum(1 for r in requests_list if r.get('status') == 'Pending' and r.get('urgency') == 'Critical')

    return render_template(
        'index.html',
        inventory=inventory,
        requests=requests_list,
        total_units=total_units,
        total_banks=total_banks,
        pending_requests=pending_requests,
        critical_alerts=critical_alerts
    )

@app.route('/admin', methods=['GET', 'POST'])
@login_required
def admin():
    if request.method == 'POST':
        bank_id = request.form['bank_id'].strip()
        blood_group = request.form['blood_group']
        units = int(request.form['units'])
        city = request.form['city'].strip()

        inventory_table.put_item(Item={
            'bank_id': bank_id,
            'blood_group': blood_group,
            'units': units,
            'city': city
        })
        flash(f'Saved {units} units of {blood_group} for {bank_id} ({city}).', 'success')
        return redirect(url_for('index'))
    return render_template('admin.html')

@app.route('/request', methods=['GET', 'POST'])
def blood_request():
    if request.method == 'POST':
        request_id = str(uuid.uuid4())[:8]
        hospital = request.form['hospital'].strip()
        blood_group = request.form['blood_group']
        units = int(request.form['units'])
        urgency = request.form['urgency']

        ist_time = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%d %b %Y, %I:%M %p")
        requests_table.put_item(Item={
            'request_id': request_id,
            'hospital': hospital,
            'blood_group': blood_group,
            'units': units,
            'urgency': urgency,
            'status': 'Pending',
            'created_at': ist_time
        })

        if urgency == 'Critical':
            try:
                sns_client.publish(
                    TopicArn=SNS_TOPIC_ARN,
                    Subject=f'CRITICAL Blood Request: {units} units of {blood_group} ({hospital})',
                    Message=(
                        f'BloodBridge Critical Alert\n\n'
                        f'Request ID: #{request_id}\n'
                        f'Hospital: {hospital}\n'
                        f'Blood Group Needed: {blood_group}\n'
                        f'Units Needed: {units}\n'
                        f'Urgency: {urgency}\n\n'
                        f'Open Dashboard: http://3.7.46.177:5000'
                    )
                )
                flash(f'CRITICAL request #{request_id} submitted & SNS email alert sent!', 'danger')
            except Exception as e:
                flash(f'Request #{request_id} saved, but SNS alert failed: {e}', 'warning')
        else:
            flash(f'Blood request #{request_id} submitted for {hospital} ({units} units of {blood_group}).', 'info')

        return redirect(url_for('index'))
    return render_template('request.html')

@app.route('/fulfill/<request_id>', methods=['POST'])
@login_required
def fulfill_request(request_id):
    req_resp = requests_table.get_item(Key={'request_id': request_id})
    req_item = req_resp.get('Item')
    if not req_item:
        flash('Request not found.', 'danger')
        return redirect(url_for('index'))

    if req_item.get('status') == 'Fulfilled':
        flash('This request is already fulfilled.', 'warning')
        return redirect(url_for('index'))

    needed_group = req_item['blood_group']
    needed_units = int(req_item['units'])

    inventory = inventory_table.scan().get('Items', [])
    matching_banks = [
        item for item in inventory
        if item.get('blood_group') == needed_group and int(item.get('units', 0)) >= needed_units
    ]

    if not matching_banks:
        flash(f'Insufficient stock! No blood bank currently has {needed_units} units of {needed_group}.', 'danger')
        return redirect(url_for('index'))

    matching_banks.sort(key=lambda x: int(x.get('units', 0)), reverse=True)
    chosen_bank = matching_banks[0]
    new_units = int(chosen_bank['units']) - needed_units

    inventory_table.update_item(
        Key={'bank_id': chosen_bank['bank_id'], 'blood_group': needed_group},
        UpdateExpression='SET units = :u',
        ExpressionAttributeValues={':u': new_units}
    )

    requests_table.update_item(
        Key={'request_id': request_id},
        UpdateExpression='SET #s = :s, fulfilled_by = :b',
        ExpressionAttributeNames={'#s': 'status'},
        ExpressionAttributeValues={':s': 'Fulfilled', ':b': chosen_bank['bank_id']}
    )

    flash(
        f'Fulfilled request #{request_id}! Deducted {needed_units} units of {needed_group} from {chosen_bank["bank_id"]} ({new_units} remaining).',
        'success'
    )
    return redirect(url_for('index'))

@app.route('/delete-request/<request_id>', methods=['POST'])
@login_required
def delete_request(request_id):
    requests_table.delete_item(Key={'request_id': request_id})
    flash(f'Deleted request #{request_id}.', 'secondary')
    return redirect(url_for('index'))

@app.route('/delete-inventory', methods=['POST'])
@login_required
def delete_inventory():
    bank_id = request.form['bank_id']
    blood_group = request.form['blood_group']
    inventory_table.delete_item(Key={'bank_id': bank_id, 'blood_group': blood_group})
    flash(f'Removed {blood_group} stock from {bank_id}.', 'secondary')
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)