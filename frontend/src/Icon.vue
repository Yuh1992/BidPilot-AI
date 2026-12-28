<script setup lang="ts">
defineOptions({ name: 'BidIcon' })
const paths = {
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  scan: 'M3 8V5a2 2 0 012-2h3m8 0h3a2 2 0 012 2v3m0 8v3a2 2 0 01-2 2h-3m-8 0H5a2 2 0 01-2-2v-3M3 12h18M8 8h8M8 16h5',
  report: 'M14 3H5v18h14V8Zm0 0v5h5M9 16v-3m3 3v-6m3 6v-2',
  compare: 'M3 7h17l-4-4m5 14H4l4 4M9 12l2 2 4-4',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2c-1.5 1-2 1-2 3m0 3v.1',
  shield: 'M12 2 3 6v5c0 5 4 9 9 11 5-2 9-6 9-11V6ZM8 12l3 3 5-6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  check: 'm5 12 5 5 9-10',
  alert: 'M12 3 2 21h20ZM12 10v4m0 3v.1',
  plus: 'M12 5v14M5 12h14',
  folder: 'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  close: 'm6 6 12 12M6 18 18 6',
  doc: 'M14 3H5v18h14V8Zm0 0v5h5M9 12h6m-6 4h5',
  refresh: 'M20 11a8 8 0 1 0-2 6m2-12v6h-6',
  stack: 'M2 7 12 2l10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5',
  left: 'm15 6-6 6 6 6',
  right: 'm9 6 6 6-6 6',
  menu: 'M3 6h18M3 12h18M3 18h18',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2',
}
defineProps<{ name: keyof typeof paths }>()
</script>
<template>
  <svg
    width="18"
    height="18"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.75"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path :d="paths[name]" />
  </svg>
</template>
