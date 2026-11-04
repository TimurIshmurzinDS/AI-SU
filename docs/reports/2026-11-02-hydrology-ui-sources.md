# Hydrology UI component sources (2026-11-02)

The frontend is React 19 + Vite with plain CSS. It already uses Lucide icons,
Leaflet, ECharts and Recharts. The redesign keeps these packages and the
existing data/API flows.

## Integrated source code

| Component | Upstream source and license | Local integration |
| --- | --- | --- |
| Table primitives | [shadcn/ui `table.tsx`](https://github.com/shadcn-ui/ui/blob/main/apps/v4/registry/new-york-v4/ui/table.tsx), [MIT license](https://github.com/shadcn-ui/ui/blob/main/LICENSE.md) | `frontend/src/components/ui/DataTable.tsx` and `.css`. React semantic table wrappers were adapted to plain CSS. Used for live EDA query tables and Data Lake dataset previews. Existing row mapping, labels, horizontal scroll and data values remain in the page components. |
| Skeleton primitive | [shadcn/ui `skeleton.tsx`](https://github.com/shadcn-ui/ui/blob/main/apps/v4/registry/new-york-v4/ui/skeleton.tsx), [MIT license](https://github.com/shadcn-ui/ui/blob/main/LICENSE.md) | `frontend/src/components/ui/Skeleton.tsx` and `.css`. Used in lazy page loading and EDA query loading. Motion is disabled under `prefers-reduced-motion`. |

The original Tailwind classes and `cn` helper were replaced with scoped CSS;
no Tailwind, Radix or motion package was added. The code remains compatible
with the project's existing React version and CSS build.

## Reviewed component libraries and reference galleries

- [21st.dev Statistics block](https://mcp.21st.dev/@shadcnui-blocks/components/stats-05) is MIT and depends only on Lucide, but its exact component source requires an account. Its grouped metric hierarchy informed the compact live-data counters; no 21st source code was copied.
- [21st.dev Search Bar with Category Filter](https://21st.dev/@cnippet-dev/components/v-group-18) is MIT with Lucide, but its source also requires an account. The existing map and catalogue searches retain their handlers and use a visually joined control style rather than importing this component.
- [shadcn/ui Chart](https://ui.shadcn.com/docs/components/base/chart) uses Recharts v3, which is already present. Existing scientific chart implementations use ECharts/Recharts directly, so replacing their wrappers was unnecessary and could disturb chart semantics.
- [Aceternity animated tabs](https://ui.aceternity.com/components/tabs) and [Magic UI Number Ticker](https://magicui.design/docs/components/number-ticker) were reviewed. Both rely on a Tailwind/shadcn style setup; animation and extra dependencies offer little benefit for this data-heavy application. The existing tabs and live values were retained.
- [Landbook](https://land-book.com/) was reviewed for restrained blue/azure SaaS composition. [Mobbin's dashboard design analysis](https://mobbin.com/blog/what-good-dashboard-design-looks-like) informed the emphasis on primary data and clear filters. [Awwwards' mobile performance guidance](https://www.awwwards.com/brainfood-mobile-performance-vol3.pdf) reinforced the choice to avoid new heavy effects. No code or image assets were taken from these galleries.

## MIT notice for adapted shadcn/ui code

MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
