# BloodBridge — 24/7 Cloud Blood Bank & Emergency Request Platform

Live Demo: **https://3.7.46.177.sslip.io**

BloodBridge is a cloud-hosted blood bank inventory and emergency request management system built with **Flask** and **AWS**.

## Architecture & Tech Stack
- **Compute:** Amazon EC2 (`t3.micro`, Amazon Linux 2023, `ap-south-1` Mumbai)
- **Web Server:** Gunicorn + Nginx reverse proxy
- **Security:** Free Let's Encrypt HTTPS/SSL via Certbot + `certbot-renew.timer`
- **Database:** Amazon DynamoDB (`BloodInventory`, `BloodRequests`)
- **Notifications:** Amazon SNS (`BloodBridge-Critical-Alerts`)
- **Access Control:** AWS IAM Role (`BloodBridge-EC2-Role`) + session-based Admin Login

## Features
- Real-time blood bank stock & hospital request dashboard (30-second auto-refresh)
- Real-time IST timestamps (`created_at`)
- Session-authenticated Admin routes (`/admin`, Fulfill, Delete)
- Automated critical-urgency alerts via Amazon SNS


## 📸 Project Screenshots

### Home Page
![Home Page](home-page.png)

### Dashboard
![Dashboard](dashboard.png)
