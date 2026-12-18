# Лабораторная работа №4. Telegram-бот в Kubernetes

Перенесли бота из ЛР 2 в Minikube. Бот отвечает в Telegram, PostgreSQL хранит переписку.

## Манифесты

- В `containers-lab4` два Deployment: `bot` и `postgres`. Бот подключается к базе через Service `postgres:5432`, данные хранятся на PVC `pgdata`.
- Перед запуском бота `db-init` создаёт таблицу `messages` и индекс. Бот и `db-init` используют образ из `Dockerfile.good`.
- У бота и базы отдельные ConfigMap и Secret, подключённые через `envFrom`. `PGDATA` задан в `postgres-config`, общие метки — в [`kustomization.yaml`](k8s/kustomization.yaml).
- PostgreSQL проверяем через `pg_isready`. У бота liveness проверяет работу процесса, readiness — ещё и доступ к `messages`.

## Запуск

Запустите Docker Desktop. Команды ниже выполняются в PowerShell из корня репозитория.

1. Скопируйте `lab4/k8s/secrets.env.example` в `lab4/k8s/secrets.env`. Заполните `TELEGRAM_BOT_TOKEN`, `POSTGRES_PASSWORD` и `GROQ_API_KEY` (или `OPENAI_API_KEY`).
2. Скопируйте `lab4/k8s/postgres.env.example` в `lab4/k8s/postgres.env` и укажите тот же `POSTGRES_PASSWORD`. Для существующей базы используйте прежний пароль.


```powershell
minikube start -p containers-lab3 --driver=docker --cpus=2 --memory=4096
docker build -f Dockerfile.good -t ai-knowledge-bot:lab4 .
minikube -p containers-lab3 image load ai-knowledge-bot:lab4
kubectl --context containers-lab3 apply -k lab4/k8s
kubectl --context containers-lab3 -n containers-lab4 rollout status deployment/postgres --timeout=3m
kubectl --context containers-lab3 -n containers-lab4 rollout status deployment/bot --timeout=5m
```

## Проверка

```powershell
kubectl --context containers-lab3 -n containers-lab4 get deploy,pods,svc,pvc
```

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

Ответ бота через Groq (`openai/gpt-oss-20b`):

![Вопрос и ответ в Telegram](screenshots/telegram.jpg)

Пересоздали под командой `kubectl --context containers-lab3 -n containers-lab4 rollout restart deployment/postgres` -- PVC не изменился. В `messages` остались оба сообщения тестового диалога с прежним текстом: `1 | user` и `2 | assistant`.
