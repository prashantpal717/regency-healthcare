# Domain: Notifications

In-app multi-channel notifications with unread badge + polling.

| Layer | Owns |
|---|---|
| Router | `notifications.py` (`/api/notifications` — list, unread-count, mark read / mark all) |
| Service | `notification_service.py` (multi-channel creation + read tracking) |
| Model | `notification.py` (12 event types: appointment / lab / prescription / refill / billing / discharge / general) |
| Frontend | `(portal)/notifications` · `components/patient/shell/PatientHeader.tsx` (bell) · doctor `NotificationBell` |
| API client | `notificationsApi` |

**Key contracts**
- Header bell polls every 30 s for unread count.
- Notifications are created server-side by domain services on lifecycle events (no direct client writes).

**Deep docs:** [`features_delivered.md §1.10`](../features_delivered.md) · [`api_reference.md`](../api_reference.md).
