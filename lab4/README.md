# Лабораторная работа №4
## Telegram AI Knowledge Bot в Kubernetes

### 1. Как переносим

Бота, Dockerfile и скрипт инициализации базы из ЛР 2, но теперь вместо Docker Compose запуском управляет Kubernetes. База доступна внутри кластера через Service `postgres`, данные хранятся в PVC `pgdata` и сохраняются при пересоздании пода.

У бота и PostgreSQL отдельные Deployment.
Init-контейнер `db-init` запускает `init_db.py` до старта бота. Если PostgreSQL ещё недоступен, Kubernetes повторяет запуск. Настройки хранятся в ConfigMap, пароль и ключи — в Secret.

### 2. Запуск

Используем сделанный ранее Minikube, эту лабораторную размещаем в `containers-lab4`.

```powershell
minikube start -p containers-lab3 --driver=docker --cpus=2 --memory=4096
docker build -f Dockerfile.good -t ai-knowledge-bot:lab4 .
minikube -p containers-lab3 image load ai-knowledge-bot:lab4
Copy-Item lab4/k8s/secrets.env.example lab4/k8s/secrets.env
notepad lab4/k8s/secrets.env
```

Укажите в `secrets.env` токен Telegram, ключ OpenAI и новый пароль PostgreSQL из латинских букв и цифр (без пробелов и спецсимволов, поскольку пароль входит в URL подключения). Сохраните файл как UTF-8 без BOM. Не добавляйте его в Git. С тем же токеном не запускайте Compose и Kubernetes одновременно: два экземпляра будут конкурировать за обновления Telegram.

```powershell
kubectl --context containers-lab3 apply -k lab4/k8s
kubectl --context containers-lab3 -n containers-lab4 rollout status deployment/bot --timeout=5m
kubectl --context containers-lab3 -n containers-lab4 get deploy,pods,svc,pvc -l app.kubernetes.io/part-of=ai-knowledge-bot
kubectl --context containers-lab3 -n containers-lab4 logs deployment/bot -c db-init
```

### 3. Проверка

Отправьте боту `/start` и один обычный вопрос. После ответа проверьте, что в базе появились записи с ролями `user` и `assistant`:

```powershell
kubectl --context containers-lab3 -n containers-lab4 exec deployment/postgres -- psql -U knowledge -d knowledge -c "SELECT role, COUNT(*) FROM messages GROUP BY role;"
```

Проверка liveness следит за тем, что цикл обработки событий бота работает, и не зависит от PostgreSQL. Проверка readiness дополнительно читает таблицу `messages`. Если PostgreSQL недоступен, под бота теряет готовность, но не перезапускается из-за сбоя базы. Readiness отражает состояние бота в Kubernetes; входящего Service у бота нет, и long polling при этом не останавливается автоматически.

Чтобы проверить сохранение данных, перезапустите PostgreSQL в учебном кластере и повторите запрос:

```powershell
kubectl --context containers-lab3 -n containers-lab4 rollout restart deployment/postgres
kubectl --context containers-lab3 -n containers-lab4 rollout status deployment/postgres --timeout=3m
```

При повторном запуске с тем же PVC используйте прежний пароль PostgreSQL. Чтобы приостановить только бота, выполните `kubectl --context containers-lab3 -n containers-lab4 scale deployment/bot --replicas=0`. Для повторного запуска укажите `--replicas=1`. Не удаляйте профиль Minikube: его использует и ЛР 3.

### 4. Запуск на практике

После запуска сделайте два скриншота: вывод `kubectl` с двумя готовыми Deployment, подами, Service и PVC в статусе `Bound`; затем диалог с ботом (вопрос и ответ). Не показывайте токены и ключи. Добавьте скриншоты в папку `lab4/screenshots/` и вставьте их в этот раздел README.
