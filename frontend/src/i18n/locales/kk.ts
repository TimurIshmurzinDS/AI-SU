const kk = {
  common: {
    loading: "Жүктелуде...",
    save: "Сақтау",
    saving: "Сақталуда...",
    cancel: "Бас тарту",
    edit: "Өңдеу",
    delete: "Жою",
    add: "Қосу",
    configure: "Баптау",
    connected: "Қосылған",
    disconnected: "Қосылмаған",
    active: "Белсенді",
    inactive: "Белсенді емес",
    status: "Күйі",
    language: "Тіл",
    theme: "Тақырып",
    light: "Ашық",
    dark: "Қараңғы",
    notSpecified: "Көрсетілмеген",
    notInitialized: "Инициализацияланбаған",
    development: "Әзірлеу",
    success: "Сәтті",
    error: "Қате",
    currentSession: "Ағымдағы сессия",
    close: "Жабу",
  },

  nav: {
    platform: "ПЛАТФОРМА",
    automationSection: "АВТОМАТТАНДЫРУ",
    dashboard: "Басқару панелі",
    dataLake: "Energy Data Lake",
    agents: "AI агенттері",
    eOtinish: "E-Otinish",
    analytics: "Аналитика",
    automation: "Автоматтандыру",
    settings: "Баптаулар",
  },

  topbar: {
    product: "AI ENERGY KZ",
    synced: "Деректер синхрондалды",
    systemOperational: "Жүйе қалыпты жұмыс істеуде",
    allServicesAvailable: "Барлық сервистер қолжетімді",
  },

  userMenu: {
    profile: "Профиль",
    settings: "Баптаулар",
    signOut: "Шығу",
    defaultUser: "AI Energy пайдаланушысы",
  },

  auth: {
    login: {
      eyebrow: "ҰЛТТЫҚ ЭНЕРГЕТИКАЛЫҚ ИНТЕЛЛЕКТ",
      title:
        "Энергетикаға арналған бірыңғай интеллектуалды платформа",
      description:
        "Energy Data Lake, салалық AI агенттері, интеллектуалды аналитика және шешім қабылдауды қолдау бір цифрлық ортада.",
      dataLakeTitle: "Energy Data Lake",
      dataLakeDescription:
        "Энергетикалық деректердің бірыңғай кеңістігі",
      agentsTitle: "AI агенттері",
      agentsDescription:
        "Интеллектуалды талдау, автоматтандыру және ұсыныстар",
      hitlTitle: "Human-in-the-Loop",
      hitlDescription:
        "AI шешімдері сараптамалық тексеруден өтеді",
      formTitle: "Платформаға кіру",
      formDescription:
        "AI Energy KZ есептік жазбасын пайдаланыңыз.",
      email: "Email",
      password: "Құпиясөз",
      emailPlaceholder: "name@organization.kz",
      passwordPlaceholder: "Құпиясөзді енгізіңіз",
      remember: "Мені есте сақтау",
      forgot: "Құпиясөзді ұмыттыңыз ба?",
      submit: "Кіру",
      submitting: "Кіру орындалуда...",
      noAccount: "Есептік жазбаңыз жоқ па?",
      register: "Тіркелу",
      emailRequired: "Email енгізіңіз.",
      passwordRequired: "Құпиясөзді енгізіңіз.",
      loginError: "Кіру орындалмады.",
      checking: "Авторизация тексерілуде...",
    },

    register: {
      eyebrow: "ЕСЕПТІК ЖАЗБА ҚҰРУ",
      title: "Есептік жазба құру",
      description:
        "Energy Data Lake, AI агенттері, аналитика және болашақ автоматтандыру платформасына қол жеткізіңіз.",
      formTitle: "Тіркелу",
      formDescription:
        "AI Energy KZ есептік жазбасын құрыңыз.",
      fullName: "Толық аты-жөні",
      fullNamePlaceholder: "Пайдаланушы аты",
      email: "Email",
      password: "Құпиясөз",
      passwordPlaceholder: "Кемінде 8 таңба",
      submit: "Есептік жазба құру",
      submitting: "Құрылуда...",
      haveAccount: "Есептік жазбаңыз бар ма?",
      login: "Кіру",
      required: "Email және құпиясөзді енгізіңіз.",
      error: "Тіркелу қатесі.",
    },
  },

  profile: {
    eyebrow: "ЕСЕПТІК ЖАЗБА",
    title: "Пайдаланушы профилі",
    description:
      "Жеке ақпаратты, интеграцияларды және AI Energy KZ платформасына қолжетімділікті басқару.",

    editProfile: "Профильді өңдеу",
    email: "Email",
    organization: "Ұйым",
    role: "Рөл",
    position: "Лауазым",
    phone: "Телефон",
    userId: "Пайдаланушы ID",
    fullName: "Толық аты-жөні",

    saveSuccess: "Профиль сәтті сақталды.",
    loadError: "Профиль деректерін жүктеу мүмкін болмады.",
    saveError: "Профильді сақтау мүмкін болмады.",

    eOtinish: {
      title: "E-Otinish интеграциясы",
      description:
        "Есептік жазбаны электрондық өтініштер жүйесімен байланыстыру.",
      initialize: "Инициализациялау",
      initialized:
        "E-Otinish интеграция жазбасы құрылды. Нақты API қосылымы кейін қосылады.",
      details:
        "Қазіргі уақытта backend интеграция күйін PostgreSQL-де сақтайды. E-Otinish API-мен нақты қосылу қолжетімді авторизация тәсілі анықталғаннан кейін іске асырылады.",
      error: "E-Otinish инициализациясы орындалмады.",
    },

    credentials: {
      title: "AI Credentials",
      description:
        "AI провайдерлері мен болашақ workflow үшін шифрланған API кілттері.",
      empty: "Credentials әлі бапталмаған.",
      add: "Credential қосу",
      provider: "Провайдер",
      name: "Атауы",
      namePlaceholder: "Claude Production",
      secret: "API key / secret",
      secretPlaceholder: "sk-...",
      save: "Credential сақтау",
      encrypting: "Шифрлануда...",
      saved: "Credential шифрланып сақталды.",
      deleted: "Credential жойылды.",
      deleteConfirm: "Осы credential жойылсын ба?",
      required:
        "Провайдерді, атауды және API кілтті көрсету қажет.",
      saveError: "Credential сақтау мүмкін болмады.",
      deleteError: "Credential жою мүмкін болмады.",
    },
  },

  settings: {
    eyebrow: "ПЛАТФОРМА",
    title: "Баптаулар",
    description:
      "Интерфейс, қауіпсіздік, хабарландырулар және интеграция баптаулары.",
    saveChanges: "Өзгерістерді сақтау",
    saved: "Баптаулар сәтті сақталды.",
    loadError: "Баптауларды жүктеу мүмкін болмады.",
    saveError: "Баптауларды сақтау мүмкін болмады.",

    appearance: {
      title: "Сыртқы көрініс",
      description: "Платформаның сыртқы көрінісін баптау.",
      theme: "Тақырып",
      themeDescription: "Ашық / қараңғы интерфейс",
    },

    notifications: {
      title: "Хабарландырулар",
      description: "Жүйелік хабарландыруларды басқару.",
      critical: "Маңызды ескертулер",
      criticalDescription:
        "Апаттық және апат алдындағы оқиғалар",
      agents: "AI агент оқиғалары",
      agentsDescription:
        "Талдаудың аяқталуы және жаңа ұсыныстар",
    },

    security: {
      title: "Қауіпсіздік",
      description:
        "Есептік жазба қауіпсіздік баптаулары.",
      password: "Құпиясөз",
      passwordDescription:
        "Пайдаланушы құпиясөзін өзгерту",
      changePassword: "Құпиясөзді өзгерту",
      sessions: "Белсенді сессиялар",
      sessionsDescription:
        "JWT сессияларын басқару",
    },

    integrations: {
      title: "Интеграциялар",
      description: "Сыртқы платформалар мен сервистер.",
      eOtinishDescription:
        "Электрондық өтініштер жүйесімен интеграция",
      aiProviders: "AI провайдерлері",
      aiProvidersDescription:
        "Anthropic, OpenAI, Gemini және басқалары",
      configureProfile: "Профильде баптау",
      credentialsProfile: "Профильдегі credentials",
    },

    platform: {
      title: "Платформа",
      description:
        "AI Energy KZ жүйелік баптаулары.",
      language: "Тіл",
      languageDescription:
        "Платформа интерфейсінің тілі",
      environment: "Орта",
      environmentDescription:
        "Қолданбаның ағымдағы ортасы",
    },

    advanced: {
      title: "Кеңейтілген",
      description:
        "Платформаның кеңейтілген баптаулары.",
      backend: "API backend",
      backendDescription: "AI Energy KZ REST API",
      storage: "Есептік жазба баптауларын сақтау",
      storageDescription:
        "PostgreSQL-де тұрақты сақтау",
    },
  },

  placeholders: {
    dataLakeTitle: "Energy Data Lake",
    dataLakeDescription:
      "Деректер көздері, деректер жиынтықтары, құжаттар және Knowledge Graph.",
    eOtinishTitle: "E-Otinish",
    eOtinishDescription:
      "Өтініштерді өңдеу және талдау үшін AI агенті.",
    analyticsTitle: "Энергетикалық аналитика",
    analyticsDescription:
      "Болжау, талдау және аномалияларды анықтау.",
    automationTitle: "Автоматтандыру",
    automationDescription:
      "AI workflow және автоматтандыру конструкторы.",
  },
};

export default kk;
