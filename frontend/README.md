# AI-Su frontend

React/Vite web application for the AI-Su hydrology and hydropower platform.

Development commands:

```bash
npm install
npm run dev
npm run build
npm run lint
npm run test:map
npm run test:e2e:map
```

## Карта водных ресурсов

Карта ограничена территорией Казахстана и получает перечень восьми водохозяйственных
бассейнов, гидрографию, спутниковые продукты и доступные сроки прогностических моделей
из API. Горизонт времени не зафиксирован в интерфейсе: GFS, IFS/AIFS и ICON показывают
только реально обнаруженные сроки конкретного запуска.

Для больших наборов полный каталог остаётся доступным поиску и инспектору, а Leaflet
отрисовывает не более 2 000 точечных объектов текущего окна на Canvas. Контрольный
набор содержит 10 000 речных объектов и 2 000 пунктов; чистый селектор должен
укладываться в 100 мс, а готовность браузерного стенда — в 8 секунд на CI-машине.

`npm run test:e2e:map` использует воспроизводимые API-заглушки и проверяет восемь
бассейнов, ограничения прогноза по модели, работу при деградации источников,
клавиатурную навигацию, масштаб 200% и отключение анимации при reduced motion.

Set `VITE_API_URL` only when the API is not available at the default local address. Full deployment and security instructions are maintained in the repository root `README.md`.
