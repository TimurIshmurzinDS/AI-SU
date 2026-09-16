const ru = {
  common: {
    loading: "Загрузка...",
    save: "Сохранить",
    saving: "Сохранение...",
    cancel: "Отмена",
    edit: "Редактировать",
    delete: "Удалить",
    add: "Добавить",
    configure: "Настроить",
    connected: "Подключено",
    disconnected: "Не подключено",
    active: "Активен",
    inactive: "Неактивен",
    status: "Статус",
    language: "Язык",
    theme: "Тема",
    light: "Светлая",
    dark: "Тёмная",
    notSpecified: "Не указано",
    notInitialized: "Не инициализировано",
    development: "Разработка",
    success: "Успешно",
    error: "Ошибка",
    currentSession: "Текущая сессия",
    close: "Закрыть",
  },

  nav: {
    platform: "ПЛАТФОРМА",
    automationSection: "АВТОМАТИЗАЦИЯ",
    dashboard: "Панель управления",
    dataLake: "Energy Data Lake",
    agents: "ИИ-агенты",
    analytics: "Аналитика",
    automation: "Автоматизация",
    settings: "Настройки",
  },

  topbar: {
    product: "AI ENERGY KZ",
    synced: "Данные синхронизированы",
    systemOperational: "Система работает",
    allServicesAvailable: "Все сервисы доступны",
  },

  userMenu: {
    profile: "Профиль",
    settings: "Настройки",
    signOut: "Выйти",
    defaultUser: "Пользователь AI Energy",
  },

  auth: {
    login: {
      eyebrow: "НАЦИОНАЛЬНАЯ ЭНЕРГЕТИЧЕСКАЯ АНАЛИТИКА",
      title:
        "Единая интеллектуальная платформа для энергетики",
      description:
        "Energy Data Lake, отраслевые ИИ-агенты, интеллектуальная аналитика и поддержка принятия решений в единой цифровой среде.",
      dataLakeTitle: "Energy Data Lake",
      dataLakeDescription:
        "Единое пространство энергетических данных",
      agentsTitle: "ИИ-агенты",
      agentsDescription:
        "Интеллектуальный анализ, автоматизация и рекомендации",
      hitlTitle: "Human-in-the-Loop",
      hitlDescription:
        "Решения ИИ проходят экспертную проверку",
      formTitle: "Вход в платформу",
      formDescription:
        "Используйте учетную запись AI Energy KZ.",
      email: "Email",
      password: "Пароль",
      emailPlaceholder: "name@organization.kz",
      passwordPlaceholder: "Введите пароль",
      remember: "Запомнить меня",
      forgot: "Забыли пароль?",
      submit: "Войти",
      submitting: "Выполняется вход...",
      noAccount: "Нет аккаунта?",
      register: "Зарегистрироваться",
      emailRequired: "Введите email.",
      passwordRequired: "Введите пароль.",
      loginError: "Не удалось выполнить вход.",
      checking: "Проверка авторизации...",
    },

    recovery: {
      brandTitle: "Безопасное восстановление доступа",
      brandDescription:
        "Получите одноразовую ссылку и задайте новый пароль для своей учетной записи AI Energy KZ.",
      forgotTitle: "Восстановление пароля",
      forgotDescription: "Укажите email, использованный при регистрации.",
      emailRequired: "Введите email.",
      send: "Получить ссылку",
      sending: "Отправка...",
      sent:
        "Если учетная запись с таким email существует, инструкции по восстановлению отправлены.",
      openDevelopmentLink: "Открыть локальную ссылку",
      developmentNote:
        "Локальный режим разработки: в рабочей среде эта ссылка отправляется по email.",
      requestError: "Не удалось запросить восстановление пароля.",
      backToLogin: "Вернуться ко входу",
      resetTitle: "Новый пароль",
      resetDescription: "Задайте новый пароль длиной не менее 12 символов.",
      newPassword: "Новый пароль",
      confirmPassword: "Повторите пароль",
      passwordPlaceholder: "Минимум 12 символов",
      confirmPlaceholder: "Введите пароль ещё раз",
      invalidLink: "Ссылка восстановления некорректна.",
      passwordLength: "Пароль должен содержать не менее 12 символов.",
      passwordMismatch: "Пароли не совпадают.",
      save: "Сохранить новый пароль",
      saving: "Сохранение...",
      resetError: "Не удалось изменить пароль.",
      resetSuccess: "Пароль успешно изменён. Теперь можно войти в систему.",
      signIn: "Перейти ко входу",
    },

    register: {
      eyebrow: "СОЗДАНИЕ АККАУНТА",
      title: "Создание учетной записи",
      description:
        "Получите доступ к Energy Data Lake, ИИ-агентам, аналитике и будущей платформе автоматизации процессов.",
      formTitle: "Регистрация",
      formDescription:
        "Создайте учетную запись AI Energy KZ.",
      fullName: "Полное имя",
      fullNamePlaceholder: "Имя пользователя",
      email: "Email",
      password: "Пароль",
      passwordPlaceholder: "Минимум 8 символов",
      submit: "Создать аккаунт",
      submitting: "Создание...",
      haveAccount: "Уже есть аккаунт?",
      login: "Войти",
      required: "Введите email и пароль.",
      error: "Ошибка регистрации.",
    },
  },

  profile: {
    eyebrow: "АККАУНТ",
    title: "Профиль пользователя",
    description:
      "Управление персональной информацией, интеграциями и доступом к AI Energy KZ.",

    editProfile: "Редактировать профиль",
    email: "Email",
    organization: "Организация",
    role: "Роль",
    position: "Должность",
    phone: "Телефон",
    userId: "ID пользователя",
    fullName: "Полное имя",

    saveSuccess: "Профиль успешно сохранён.",
    loadError: "Не удалось загрузить данные профиля.",
    saveError: "Не удалось сохранить профиль.",

    credentials: {
      title: "AI Credentials",
      description:
        "Зашифрованные API-ключи для AI-провайдеров и будущих workflow.",
      empty: "Credentials ещё не настроены.",
      add: "Добавить credential",
      provider: "Провайдер",
      name: "Название",
      namePlaceholder: "Claude Production",
      secret: "API key / secret",
      secretPlaceholder: "sk-...",
      save: "Сохранить credential",
      encrypting: "Шифрование...",
      saved: "Credential зашифрован и сохранён.",
      deleted: "Credential удалён.",
      deleteConfirm: "Удалить этот credential?",
      required:
        "Необходимо указать провайдера, название и API-ключ.",
      saveError: "Не удалось сохранить credential.",
      deleteError: "Не удалось удалить credential.",
    },
  },

  settings: {
    eyebrow: "ПЛАТФОРМА",
    title: "Настройки",
    description:
      "Настройки интерфейса, безопасности, уведомлений и интеграций платформы.",
    saveChanges: "Сохранить изменения",
    saved: "Настройки успешно сохранены.",
    loadError: "Не удалось загрузить настройки.",
    saveError: "Не удалось сохранить настройки.",

    appearance: {
      title: "Внешний вид",
      description: "Настройка внешнего вида платформы.",
      theme: "Тема",
      themeDescription: "Светлый / тёмный интерфейс",
    },

    notifications: {
      title: "Уведомления",
      description: "Управление системными уведомлениями.",
      critical: "Критические уведомления",
      criticalDescription:
        "Аварийные и предаварийные события",
      agents: "События ИИ-агентов",
      agentsDescription:
        "Завершение анализа и новые рекомендации",
    },

    security: {
      title: "Безопасность",
      description:
        "Настройки безопасности учетной записи.",
      password: "Пароль",
      passwordDescription:
        "Изменение пароля пользователя",
      changePassword: "Изменить пароль",
      sessions: "Активные сессии",
      sessionsDescription:
        "Управление JWT-сессиями",
    },

    integrations: {
      title: "Интеграции",
      description: "Внешние платформы и сервисы.",
      aiProviders: "AI-провайдеры",
      aiProvidersDescription:
        "Anthropic, OpenAI, Gemini и другие",
      credentialsProfile: "Credentials в профиле",
    },

    platform: {
      title: "Платформа",
      description:
        "Системные настройки AI Energy KZ.",
      language: "Язык",
      languageDescription:
        "Язык интерфейса платформы",
      environment: "Окружение",
      environmentDescription:
        "Текущее окружение приложения",
    },

    advanced: {
      title: "Расширенные",
      description:
        "Расширенные настройки платформы.",
      backend: "API backend",
      backendDescription: "REST API AI Energy KZ",
      storage: "Хранилище настроек аккаунта",
      storageDescription:
        "Постоянное хранение в PostgreSQL",
    },
  },

  placeholders: {
    dataLakeTitle: "Energy Data Lake",
    dataLakeDescription:
      "Источники данных, наборы данных, документы и Knowledge Graph.",
    analyticsTitle: "Энергетическая аналитика",
    analyticsDescription:
      "Прогнозирование, анализ и обнаружение аномалий.",
    automationTitle: "Автоматизация",
    automationDescription:
      "Конструктор AI workflow и автоматизаций.",
  },
};

export default ru;
