# Lab 3. Nextcloud и PostgreSQL в Kubernetes

Разворачиваем Nextcloud и PostgreSQL в локальном кластере Minikube. В манифестах есть три доработки:

- У PostgreSQL и Nextcloud свои ConfigMap и Secret. Kustomize создаёт Secret PostgreSQL из `postgres.env`, а Secret Nextcloud из `nextcloud.env`. В Secret Nextcloud хранятся данные для входа в базу и пароль администратора.
- Настройки Nextcloud вынесли в ConfigMap. Приложение подключается к базе через сервис `postgres-service`. Init-контейнер ждёт, пока PostgreSQL начнёт принимать подключения, и только после этого запускается Nextcloud.
- Startup-проба даёт Apache время на запуск. Liveness-проба проверяет, что Apache принимает соединения. Readiness-проба проверяет `/status.php` и возможность прочитать таблицу `appconfig` с учётными данными приложения.

## Запуск

На Windows нужны Minikube, kubectl и запущенный Docker Desktop в режиме Linux-контейнеров. Выполните команды в PowerShell из папки лабораторной:

```powershell
minikube start -p containers-lab3 --driver=docker --cpus=2 --memory=4096
Copy-Item k8s/postgres.env.example k8s/postgres.env
Copy-Item k8s/nextcloud.env.example k8s/nextcloud.env
```

Укажите одинаковые `POSTGRES_USER` и `POSTGRES_PASSWORD` в обоих файлах, чтобы Nextcloud мог подключиться к базе. Для `NEXTCLOUD_ADMIN_PASSWORD` задайте отдельный пароль. Файлы с паролями в Git не добавляйте.

```powershell
kubectl --context containers-lab3 apply -k k8s
kubectl --context containers-lab3 -n containers-lab3 rollout status deployment/nextcloud --timeout=8m
kubectl --context containers-lab3 -n containers-lab3 get deployments,pods,svc,configmaps,secrets
kubectl --context containers-lab3 -n containers-lab3 port-forward svc/nextcloud 8080:80
```

Оставьте PowerShell открытым и перейдите на <http://localhost:8080>. Войдите как `labadmin` с паролем из `k8s/nextcloud.env`.

## Проверка

В Minikube оба пода запустились: в столбце READY было `1/1`, в STATUS — `Running`. После входа открылась панель Nextcloud.

![Ресурсы Kubernetes](screenshots/kubernetes-resources.jpg)

![Панель Nextcloud после входа](screenshots/nextcloud-dashboard.jpg)

На скриншотах показан первый запуск. После разделения конфигурации проверили сборку командой `kubectl kustomize k8s` без повторного развёртывания.

## Контрольные вопросы

**Важен ли порядок применения манифестов?** Service и Deployment можно создать в любом порядке: сервис находит поды по меткам. Пространство имён нужно создать первым. Контейнеры не запустятся, пока не появятся ConfigMap и Secret, на которые они ссылаются.

**Что будет, если уменьшить число реплик PostgreSQL до нуля, а затем снова запустить одну?** Сервис останется, но без пода запросы к базе не пройдут. При удалении пода временный том `emptyDir` удаляется вместе с данными. PostgreSQL запустится с пустой базой, поэтому Nextcloud не пройдёт проверку готовности, даже если сама база уже принимает подключения.
