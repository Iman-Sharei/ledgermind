# LedgerMind mobile (Expo)

Poolaki IA (5 tabs + FAB), Wise/Revolut-light tokens, wired to Django `/api/...`.

## Run

```bash
# terminal 1 — API
cd backend && python manage.py runserver 0.0.0.0:8000

# terminal 2 — Expo
cd mobile && npm start
```

Auth: register/login against `/api/auth/`. Tokens in SecureStore (AsyncStorage on web).

## API base URL

| Client | Default |
|--------|---------|
| iOS sim / web | `http://127.0.0.1:8000` |
| Android emulator | `http://10.0.2.2:8000` |
| Physical device | `EXPO_PUBLIC_API_URL=http://<LAN-IP>:8000` |

Override via `app.json` → `expo.extra.apiUrl` or `EXPO_PUBLIC_API_URL`.

## Screens ↔ endpoints

| Screen | API |
|--------|-----|
| Home | `GET /api/ledger/home/`, `GET /api/agent/strip/` |
| Assets | `GET /api/assets/summary/` |
| Reports | `GET /api/reports/month/` |
| Budget | `GET /api/budget/month/` |
| Due | `GET /api/dues/hub/`, `GET /api/dues/parties/` |
| FAB modal | `POST /api/ledger/transactions/`, `POST /api/ledger/transfers/`, `GET /api/ledger/categories/` |

Stitch project: [LedgerMind — Personal Finance + Agent](https://stitch.withgoogle.com/projects/2645637194479659422) · design system `assets/f9621a2adb3f445eaa91c7ec1dcd1fd4`.
