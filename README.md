# Epic Giveaway Agent

Ежедневный агент проверяет суточную Mystery Game в Epic Games Store и отправляет письмо через Gmail API. Python-зависимости не нужны.

## Что делает агент

- Запрашивает публичный каталог Epic Games Store для региона RU.
- Ищет активную бесплатную акцию BASE_GAME с окном примерно 24 часа.
- Не включает недельные раздачи, DLC, наборы, дополнения, демоверсии и Epic Extras.
- Отправляет одно письмо с игрой, сроком окончания по Москве и прямой ссылкой.
- Если отдельная суточная игра не найдена, отправляет письмо об этом.
- Если проверка или отправка не удалась, GitHub Actions завершает запуск ошибкой.

Проект не входит в аккаунт Epic и не забирает игру автоматически.

## Расписание

GitHub Actions запускает проверку ежедневно в 16:07 UTC, то есть в 19:07 МСК. Ручной запуск доступен через вкладку Actions.

GitHub может задерживать scheduled workflows при высокой нагрузке. 19:07 — запланированное время, а не гарантия доставки ровно в эту минуту.

## Первоначальная настройка Gmail API

Агент отправляет письма через официальный Gmail API с OAuth-разрешением только на отправку: `https://www.googleapis.com/auth/gmail.send`. Пароль Google и пароль приложения не используются. Refresh token хранится только в GitHub Secrets.

### 1. Создай Google Cloud project и включи API

1. Открой [Google Cloud Console](https://console.cloud.google.com/).
2. Создай отдельный проект для Epic Giveaway Agent.
3. Открой API Library, найди **Gmail API** и нажми **Enable**.
4. Открой Google Auth Platform и настрой экран согласия. Для личного использования выбери External и укажи адрес своей Gmail-почты.
5. В Data Access добавь только scope `https://www.googleapis.com/auth/gmail.send`.
6. Для постоянного ежедневного использования установи Publishing status **In production**. В режиме Testing refresh token для внешнего приложения обычно истекает через 7 дней. Для личного приложения Google описывает исключение из проверки, но может показывать предупреждение о непроверенном приложении. Продолжай только если на экране согласия указаны название и проект, которые ты сам создал.
7. В Clients создай OAuth client ID типа **Desktop app**. Сохрани Client ID и Client Secret. Не загружай их в GitHub как обычные файлы и не публикуй.

Если Google Cloud сообщает, что аккаунт не может создавать проекты или управлять OAuth-настройками из-за возрастных или семейных ограничений, попроси родителя или опекуна помочь с настройкой. Не обходи возрастные ограничения и не указывай ложные данные.

### 2. Получи refresh token на своём компьютере

1. Скачай ZIP репозитория через GitHub: **Code → Download ZIP**.
2. Распакуй архив.
3. Открой PowerShell в папке проекта.
4. Запусти:

   `py get_gmail_refresh_token.py`

5. Введи OAuth Client ID и Client Secret. Client Secret вводится скрыто.
6. Браузер откроет страницу Google. Войди в ту Gmail-почту, с которой агент должен отправлять письма, и разреши отправку писем.
7. Вернись в PowerShell. Скрипт выведет refresh token. Он не сохраняет токен в файл.

Не отправляй refresh token в чаты и не добавляй его в исходный код, README, Issues или коммиты.

### 3. Добавь GitHub Secrets

Открой [Settings → Secrets and variables → Actions](https://github.com/zdcki/epic-giveaway-agent/settings/secrets/actions) и создай пять **Repository secrets**:

| Имя секрета | Значение |
|---|---|
| `GMAIL_USER` | Gmail-адрес, которым агент авторизовался и отправляет письма |
| `GMAIL_CLIENT_ID` | OAuth Client ID из Google Cloud |
| `GMAIL_CLIENT_SECRET` | OAuth Client Secret из Google Cloud |
| `GMAIL_REFRESH_TOKEN` | Refresh token, который вывел локальный скрипт |
| `MAIL_TO` | `zenushkindima513@gmail.com,zenushkin.dima@mail.ru` |

Секреты нельзя отправлять в сообщения или коммиты. Их значения нельзя увидеть после сохранения в GitHub.

Старые `SMTP_USER` и `SMTP_PASSWORD` больше не используются. Их можно удалить после успешной проверки Gmail API.

## Первый тест отправки

1. Открой вкладку [Actions](https://github.com/zdcki/epic-giveaway-agent/actions).
2. Выбери **Daily Epic giveaway email**.
3. Нажми **Run workflow**, выбери ветку `main` и подтверди запуск.
4. Дождись завершения обеих задач: `tests` и `send-daily-email`.
5. Проверь Gmail и Mail.ru.

Push-запуски проверяют только тесты кода; отправка писем на push намеренно пропускается. Для настоящего теста письма нужен ручной запуск или расписание. Статус Gmail API `success` означает, что Gmail принял сообщение; конечная доставка и папка «Входящие» зависят от почтовых провайдеров.

## Переменные окружения для локального запуска

- `GMAIL_USER`
- `GMAIL_CLIENT_ID`
- `GMAIL_CLIENT_SECRET`
- `GMAIL_REFRESH_TOKEN`
- `MAIL_TO`
- `EPIC_COUNTRY` (по умолчанию RU)
- `EPIC_LOCALE` (по умолчанию ru-RU)

Затем выполни `py epic_agent.py`.

## Тесты

`py -m unittest discover -s tests -v`

## Ограничения

- Используется публичный, но не документированный Epic Store catalog endpoint. Epic может изменить его структуру.
- Регион проверки задаётся через EPIC_COUNTRY. Это не подтверждает доступность игры в аккаунтах других регионов.
- Фильтр суточной акции основан на окне промо 18–30 часов и типе BASE_GAME. Если Epic изменит длительность Mystery Games или формат каталога, запуск завершится ошибкой или не найдёт игру.
- Google может отозвать refresh token, например после отзыва доступа пользователем или длительного неиспользования. Если OAuth перестанет работать, получи новый token и обнови GitHub Secret.
- GitHub Actions не гарантирует запуск минута в минуту.
