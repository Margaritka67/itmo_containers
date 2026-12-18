# Лабораторная работа №4. Telegram-бот в Kubernetes

Перенесли в Kubernetes бота из LR 2. Бот отвечает на вопросы в Telegram и сохраняет диалоги в PostgreSQL. Для проверки использовали Minikube и бесплатный тариф Groq (также есть опция использовать OpenAI API).

## Как устроено приложение

В пространстве имён `containers-lab4` два Deployment: `bot` и `postgres`. Бот подключается к базе через внутренний Service `postgres` на порту `5432`. Когда под PostgreSQL пересоздаётся, новый под подключает тот же том через PVC `pgdata`, поэтому история переписки сохраняется.

Сначала `db-init` ждёт, пока база станет доступна, и запускает `init_db.py`, который создаёт таблицу сообщений и индекс. После этого стартует бот. Оба контейнера используют образ `ai-knowledge-bot:lab4`, собранный из `Dockerfile.good`.

| Компонент | ConfigMap | Secret |
|---|---|---|
| Бот и `db-init` | `bot-config` | `bot-secrets` |
| PostgreSQL | `postgres-config` | `postgres-secrets` |

Настройки подключаем через `envFrom`. Путь к данным PostgreSQL (`PGDATA`) указан в `postgres-config`, а общие метки `app.kubernetes.io/part-of=ai-knowledge-bot` и `app.kubernetes.io/managed-by=kustomize` — в `kustomization.yaml`.

Для PostgreSQL используем `pg_isready`. У бота liveness проверяет, не завис ли процесс, а readiness — ещё и доступна ли таблица `messages`. Если база недоступна, readiness не проходит, но бот из-за этого не перезапускается. Работу Telegram и API модели проверяем отдельно: отправляем боту вопрос и смотрим, приходит ли ответ.

## Запуск

Откройте Docker Desktop и выполните команды в PowerShell из корня репозитория. Можно использовать профиль Minikube из LR 3. Если его ещё нет, первая команда создаст его.

```powershell
minikube start -p containers-lab3 --driver=docker --cpus=2 --memory=4096
docker build -f Dockerfile.good -t ai-knowledge-bot:lab4 .
minikube -p containers-lab3 image load ai-knowledge-bot:lab4
```

Скопируйте шаблон настроек для бота:

```powershell
Copy-Item lab4/k8s/secrets.env.example lab4/k8s/secrets.env
```

В `lab4/k8s/secrets.env` заполните `TELEGRAM_BOT_TOKEN`, `POSTGRES_PASSWORD` и ключ API желаемой LLM.

Скопируйте тот же пароль в отдельный файл для PostgreSQL.

Примените манифесты и дождитесь запуска базы и бота:

```powershell
kubectl --context containers-lab3 apply -k lab4/k8s
kubectl --context containers-lab3 -n containers-lab4 rollout status deployment/postgres --timeout=3m
kubectl --context containers-lab3 -n containers-lab4 rollout status deployment/bot --timeout=5m
```

## Проверка

```powershell
kubectl --context containers-lab3 -n containers-lab4 get deploy,pods,svc,pvc
```

При проверке у обоих Deployment было по одной готовой реплике. Оба пода работали без перезапусков, PVC `pgdata` получил статус `Bound`.

```text
NAME                       READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/bot        1/1     1            1           5h1m
deployment.apps/postgres   1/1     1            1           5h1m

NAME                            READY   STATUS    RESTARTS   AGE
pod/bot-64c4f8787b-55rnh        1/1     Running   0          6m24s
pod/postgres-5b5559f576-49g9p   1/1     Running   0          5m14s

NAME               TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)    AGE
service/postgres   ClusterIP   10.105.119.90   <none>        5432/TCP   5h1m

NAME                           STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE
persistentvolumeclaim/pgdata   Bound    pvc-3837ed3c-4e29-493c-bdc3-c50f9f1a9f3c   1Gi        RWO            standard       <unset>                 5h1m
```

Пример вопроса боту в телеграме:

![Тестовый вопрос и ответ бота в Telegram](screenshots/telegram.jpg)

После ответа в таблице `messages` появились две строки: вопрос с ролью `user` и ответ с ролью `assistant`. Чтобы проверить запись своего диалога, можно выполнить:

```powershell
kubectl --context containers-lab3 -n containers-lab4 exec deployment/postgres -- psql -U knowledge -d knowledge -c "SELECT role, COUNT(*) FROM messages GROUP BY role;"
```

### Перезапуск базы

Пересоздание под PostgreSQL без удаления PVC:

```powershell
kubectl --context containers-lab3 -n containers-lab4 rollout restart deployment/postgres
kubectl --context containers-lab3 -n containers-lab4 rollout status deployment/postgres --timeout=3m
kubectl --context containers-lab3 -n containers-lab4 exec deployment/postgres -- psql -U knowledge -d knowledge -c "SELECT role, COUNT(*) FROM messages GROUP BY role;"
```

Под меняется, PVC остается тем же. После перезапуска и вопрос, и ответ из теста сохранились с теми же идентификаторами и текстом.

```sql
SELECT id, role FROM messages WHERE id IN (1, 2) ORDER BY id;
```

```text
 id |   role
----+-----------
  1 | user
  2 | assistant
(2 rows)
```
