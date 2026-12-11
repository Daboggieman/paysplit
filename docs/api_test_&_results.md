## sign-up

```bash
recoding@leef-HP-All-in-One-22-df0xxx:~$ curl -s -X POST https://paysplit-api-gynl.onrender.com/api/v1/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"adaraph722@gmail.com","Randompassword.","pay_day":29}'
{"error":{"code":"VALIDATION_ERROR","details":{"pay_day":["Must be greater than or equal to 1 and less than or equal to 28."]},"message":"Request validation failed."}}
recoding@leef-HP-All-in-One-22-df0xxx:~$ curl -s -X POST https://paysplit-api-gynl.onrender.com/api/v1/auth/signup   -H 'Content-Type: application/json'   -d '{"email":"adaraph722@gmail.com","password":"B3317a17272.","pay_day":28}'
{"accounts":[{"id":14,"kind":"wallet","label":"Wallet"},{"id":15,"kind":"salary_source","label":"Salary source"},{"id":16,"kind":"in_transit","label":"In transit"}],"user":{"email":"adaraph722@gmail.com","id":4,"pay_day":28}}
recoding@leef-HP-All-in-One-22-df0xxx:~$ 
```
---

## login
```bash
recoding@leef-HP-All-in-One-22-df0xxx:~$ TOKEN=$(curl -s https://paysplit-api-gynl.onrender.com/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"adaraph722@gmail.com","password":"Randompassword."}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

```
---

## confirm identity
```bash
recoding@leef-HP-All-in-One-22-df0xxx:~$ curl -s https://paysplit-api-gynl.onrender.com/api/v1/auth/me -H "Authorization: Bearer $TOKEN"
{"email":"adaraph722@gmail.com","id":4,"pay_day":28}

```
---

## create split-to destination 