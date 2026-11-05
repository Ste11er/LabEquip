<script setup lang="ts">
defineProps<{
  name:
    | 'lab'
    | 'search'
    | 'calendar'
    | 'user'
    | 'plus'
    | 'arrow'
    | 'pin'
    | 'bell'
    | 'equipment'
    | 'logout'
}>()
</script>
<template>
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path
      v-if="name === 'lab'"
      d="M9 3h6m-5 0v6L4 19a1.3 1.3 0 0 0 1.1 2h13.8a1.3 1.3 0 0 0 1.1-2L14 9V3M7.5 15h9"
    />
    <template v-else-if="name === 'search'">
      <circle cx="10.5" cy="10.5" r="7" />
      <path d="m16 16 5 5" />
    </template>
    <template v-else-if="name === 'calendar'">
      <rect x="3" y="5" width="18" height="16" rx="3" />
      <path d="M7 3v4M17 3v4M3 11h18m-14 5 3 3 7-6" />
    </template>
    <template v-else-if="name === 'user'">
      <circle cx="12" cy="8" r="4" />
      <path d="M4 21v-2a8 8 0 0 1 16 0v2" />
    </template>
    <path v-else-if="name === 'plus'" d="M12 4v16M4 12h16" />
    <path v-else-if="name === 'arrow'" d="M4 12h16m-6-6 6 6-6 6" />
    <template v-else-if="name === 'pin'">
      <path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 0 1 14 0Z" />
      <circle cx="12" cy="10" r="2.5" />
    </template>
    <path
      v-else-if="name === 'bell'"
      d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"
    />
    <template v-else-if="name === 'equipment'">
      <rect x="3" y="4" width="18" height="13" rx="2" />
      <path d="m6 11 3-3 3 5 3-4 3 2M8 21h8M12 17v4" />
    </template>
    <path v-else-if="name === 'logout'" d="M9 4H5v16h4m5-12 4 4-4 4m-5-4h12" />
  </svg>
</template>
