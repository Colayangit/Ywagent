<template>
  <svg class="more-dots" width="20" height="20" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
    <circle v-for="x in [4.5,10,15.5]" :key="x" :cx="x" cy="10" r="1.55" />
  </svg>
</template>
