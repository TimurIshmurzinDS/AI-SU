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
    loadError: "Не удалось загрузить данные.",
    enabled: "Включено",
    disabled: "Выключено",
  },

  nav: {
    platform: "ПЛАТФОРМА",
    automationSection: "АВТОМАТИЗАЦИЯ",
    dashboard: "Панель управления",
    dataLake: "Energy Data Lake",
    reports: "Отчёты",
    map: "Карта",
    weather: "Weather forecast",
    agents: "ИИ-агенты",
    analytics: "Аналитика",
    automation: "Автоматизация",
    settings: "Настройки",
    about: "О проекте",
  },

  topbar: {
    product: "AI-SU",
    synced: "Данные синхронизированы",
    systemOperational: "Система работает",
    allServicesAvailable: "Все сервисы доступны",
  },

  userMenu: {
    profile: "Профиль",
    openAccount: "Открыть аккаунт",
    settings: "Настройки",
    themeAndSettings: "Тема и параметры",
    signOut: "Выйти",
    endSession: "Завершить сеанс",
    ariaLabel: "Меню пользователя",
    defaultUser: "Пользователь AI-Su",
  },

  themeToggle: {
    enableDark: "Включить тёмную тему",
    enableLight: "Включить светлую тему",
    dark: "Тёмная тема",
    light: "Светлая тема",
  },

  auth: {
    login: {
      eyebrow: "ГИДРОЛОГИЯ И ЭНЕРГЕТИЧЕСКАЯ АНАЛИТИКА",
      title:
        "Интеллектуальная платформа водных ресурсов",
      description:
        "Гидрологические карты, наблюдения, прогнозы и энергетические данные в единой аналитической среде.",
      dataLakeTitle: "Energy Data Lake",
      dataLakeDescription:
        "Единое пространство водных и энергетических данных",
      agentsTitle: "ИИ-агенты",
      agentsDescription:
        "Интеллектуальный анализ, автоматизация и рекомендации",
      hitlTitle: "Human-in-the-Loop",
      hitlDescription:
        "Решения ИИ проходят экспертную проверку",
      formTitle: "Вход в платформу",
      formDescription:
        "Используйте учетную запись AI-Su.",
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
        "Получите одноразовую ссылку и задайте новый пароль для своей учетной записи AI-Su.",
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
        "Создайте учетную запись AI-Su.",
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
      "Управление персональной информацией, интеграциями и доступом к AI-Su.",

    editProfile: "Редактировать профиль",
    email: "Email",
    organization: "Организация",
    role: "Роль",
    position: "Должность",
    phone: "Телефон",
    userId: "ID пользователя",
    fullName: "Полное имя",
    loading: "Загрузка профиля...",
    defaultUser: "Пользователь AI-Su",

    saveSuccess: "Профиль успешно сохранён.",
    loadError: "Не удалось загрузить данные профиля.",
    saveError: "Не удалось сохранить профиль.",

    credentials: {
      loading: "Загрузка ключей…",
      loadError: "Не удалось загрузить ключи.",
      retry: "Повторить",

      title: "API-ключи",
      description:
        "Зашифрованный персональный API-ключ Anthropic Claude.",
      empty: "API-ключи ещё не добавлены.",
      add: "Добавить ключ",
      provider: "Провайдер",
      name: "Название",
      namePlaceholder: "Claude Production",
      secret: "API-ключ",
      secretPlaceholder: "sk-...",
      save: "Сохранить ключ",
      encrypting: "Шифрование...",
      saved: "API-ключ зашифрован и сохранён.",
      deleted: "API-ключ удалён.",
      deleteConfirm: "Удалить этот API-ключ?",
      required:
        "Необходимо указать провайдера, название и API-ключ.",
      saveError: "Не удалось сохранить ключ.",
      deleteError: "Не удалось удалить ключ.",
    },
    security: {
      title: "Безопасность",
      description: "Изменение пароля вашей учётной записи.",
      change: "Сменить пароль",
      current: "Текущий пароль",
      currentPlaceholder: "Введите текущий пароль",
      next: "Новый пароль",
      nextPlaceholder: "Минимум 12 символов",
      confirm: "Подтвердите новый пароль",
      confirmPlaceholder: "Повторите новый пароль",
      save: "Сохранить пароль",
      tooShort: "Новый пароль должен содержать не менее 12 символов.",
      mismatch: "Новый пароль и подтверждение не совпадают.",
      same: "Новый пароль должен отличаться от текущего.",
      changed: "Пароль успешно изменён.",
      changeError: "Не удалось изменить пароль.",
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
      currentPlaceholder: "Текущий пароль",
      newPlaceholder: "Новый пароль (минимум 12 символов)",
      changed: "Пароль изменён",
      changeError: "Не удалось изменить пароль",
    },

    integrations: {
      title: "Интеграции",
      description: "Внешние платформы и сервисы.",
      aiProviders: "AI-провайдеры",
      aiProvidersDescription:
        "Anthropic Claude",
      credentialsProfile: "Credentials в профиле",
      agentModelTitle: "Модель ИИ-агентов",
      agentModelDescription: "Провайдер, проектный или персональный ключ и доступная модель",
      projectCredential: "Ключ проекта (.env)",
      getModels: "Получить модели",
      modelId: "ID модели",
      llmReady: "LLM подключена",
      llmAuthError: "Ошибка авторизации LLM-провайдера. Проверьте API-ключ в настройках.",
      modelUnavailable: "Ключ принят, но выбранная модель недоступна. Получите список моделей и выберите доступную.",
      credentialSource: "источник ключа",
      personal: "персональный",
      project: "проект .env",
      modelsError: "Не удалось получить модели",
    },

    platform: {
      title: "Платформа",
      description:
        "Системные настройки AI-Su.",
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
      backendDescription: "REST API AI-Su",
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
