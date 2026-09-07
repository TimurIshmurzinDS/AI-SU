const en = {
  common: {
    loading: "Loading...",
    save: "Save",
    saving: "Saving...",
    cancel: "Cancel",
    edit: "Edit",
    delete: "Delete",
    add: "Add",
    configure: "Configure",
    connected: "Connected",
    disconnected: "Not connected",
    active: "Active",
    inactive: "Inactive",
    status: "Status",
    language: "Language",
    theme: "Theme",
    light: "Light",
    dark: "Dark",
    notSpecified: "Not specified",
    notInitialized: "Not initialized",
    development: "Development",
    success: "Success",
    error: "Error",
    currentSession: "Current session",
    close: "Close",
  },

  nav: {
    platform: "PLATFORM",
    automationSection: "AUTOMATION",
    dashboard: "Dashboard",
    dataLake: "Energy Data Lake",
    agents: "AI Agents",
    eOtinish: "E-Otinish",
    analytics: "Analytics",
    automation: "Automation",
    settings: "Settings",
  },

  topbar: {
    product: "AI ENERGY KZ",
    synced: "Data synced",
    systemOperational: "System operational",
    allServicesAvailable: "All services available",
  },

  userMenu: {
    profile: "Profile",
    settings: "Settings",
    signOut: "Sign out",
    defaultUser: "AI Energy User",
  },

  auth: {
    login: {
      eyebrow: "NATIONAL ENERGY INTELLIGENCE",
      title:
        "Unified intelligent platform for the energy sector",
      description:
        "Energy Data Lake, industry AI agents, intelligent analytics, and decision support in a unified digital environment.",
      dataLakeTitle: "Energy Data Lake",
      dataLakeDescription:
        "Unified environment for energy data",
      agentsTitle: "AI Agents",
      agentsDescription:
        "Intelligent analysis, automation, and recommendations",
      hitlTitle: "Human-in-the-Loop",
      hitlDescription:
        "AI decisions pass expert review",
      formTitle: "Sign in",
      formDescription:
        "Use your AI Energy KZ account.",
      email: "Email",
      password: "Password",
      emailPlaceholder: "name@organization.kz",
      passwordPlaceholder: "Enter password",
      remember: "Remember me",
      forgot: "Forgot password?",
      submit: "Sign in",
      submitting: "Signing in...",
      noAccount: "Don't have an account?",
      register: "Register",
      emailRequired: "Enter your email.",
      passwordRequired: "Enter your password.",
      loginError: "Unable to sign in.",
      checking: "Checking authentication...",
    },

    register: {
      eyebrow: "ACCOUNT CREATION",
      title: "Create an account",
      description:
        "Access the Energy Data Lake, AI agents, analytics, and the future automation platform.",
      formTitle: "Register",
      formDescription:
        "Create your AI Energy KZ account.",
      fullName: "Full name",
      fullNamePlaceholder: "User name",
      email: "Email",
      password: "Password",
      passwordPlaceholder: "At least 8 characters",
      submit: "Create account",
      submitting: "Creating...",
      haveAccount: "Already have an account?",
      login: "Sign in",
      required: "Enter email and password.",
      error: "Registration failed.",
    },
  },

  profile: {
    eyebrow: "ACCOUNT",
    title: "User Profile",
    description:
      "Manage personal information, integrations, and access to AI Energy KZ.",

    editProfile: "Edit profile",
    email: "Email",
    organization: "Organization",
    role: "Role",
    position: "Position",
    phone: "Phone",
    userId: "User ID",
    fullName: "Full name",

    saveSuccess: "Profile saved successfully.",
    loadError: "Failed to load profile data.",
    saveError: "Failed to save profile.",

    eOtinish: {
      title: "E-Otinish Integration",
      description:
        "Connect the account to the electronic appeals system.",
      initialize: "Initialize",
      initialized:
        "E-Otinish integration record initialized. Real API connection will be added separately.",
      details:
        "The backend currently stores the integration state in PostgreSQL. The real E-Otinish API connection will be implemented after an available authentication method is determined.",
      error: "Failed to initialize E-Otinish.",
    },

    credentials: {
      title: "AI Credentials",
      description:
        "Encrypted API credentials for AI providers and future workflows.",
      empty: "No credentials configured.",
      add: "Add credential",
      provider: "Provider",
      name: "Credential name",
      namePlaceholder: "Claude Production",
      secret: "API key / secret",
      secretPlaceholder: "sk-...",
      save: "Save credential",
      encrypting: "Encrypting...",
      saved: "Credential encrypted and saved.",
      deleted: "Credential deleted.",
      deleteConfirm: "Delete this credential?",
      required:
        "Provider, credential name, and API key are required.",
      saveError: "Failed to save credential.",
      deleteError: "Failed to delete credential.",
    },
  },

  settings: {
    eyebrow: "PLATFORM",
    title: "Settings",
    description:
      "Interface, security, notification, and integration settings.",
    saveChanges: "Save changes",
    saved: "Settings saved successfully.",
    loadError: "Failed to load settings.",
    saveError: "Failed to save settings.",

    appearance: {
      title: "Appearance",
      description: "Configure the platform appearance.",
      theme: "Theme",
      themeDescription: "Light / Dark interface",
    },

    notifications: {
      title: "Notifications",
      description: "Manage system notifications.",
      critical: "Critical alerts",
      criticalDescription:
        "Emergency and pre-emergency events",
      agents: "AI agent events",
      agentsDescription:
        "Completed analyses and new recommendations",
    },

    security: {
      title: "Security",
      description: "Account security settings.",
      password: "Password",
      passwordDescription: "Change user password",
      changePassword: "Change password",
      sessions: "Active sessions",
      sessionsDescription: "JWT session management",
    },

    integrations: {
      title: "Integrations",
      description: "External platforms and services.",
      eOtinishDescription:
        "Government appeals integration",
      aiProviders: "AI providers",
      aiProvidersDescription:
        "Anthropic, OpenAI, Gemini, and others",
      configureProfile: "Configure in profile",
      credentialsProfile: "Credentials in profile",
    },

    platform: {
      title: "Platform",
      description: "AI Energy KZ system settings.",
      language: "Language",
      languageDescription:
        "Platform interface language",
      environment: "Environment",
      environmentDescription:
        "Current application environment",
    },

    advanced: {
      title: "Advanced",
      description: "Advanced platform settings.",
      backend: "API backend",
      backendDescription: "AI Energy KZ REST API",
      storage: "Account settings storage",
      storageDescription:
        "PostgreSQL persistent storage",
    },
  },

  placeholders: {
    dataLakeTitle: "Energy Data Lake",
    dataLakeDescription:
      "Data sources, datasets, documents, and the Knowledge Graph.",
    eOtinishTitle: "E-Otinish",
    eOtinishDescription:
      "AI agent for processing and analyzing appeals.",
    analyticsTitle: "Energy Analytics",
    analyticsDescription:
      "Forecasting, analysis, and anomaly detection.",
    automationTitle: "Automation",
    automationDescription:
      "AI workflow and automation builder.",
  },
};

export default en;
