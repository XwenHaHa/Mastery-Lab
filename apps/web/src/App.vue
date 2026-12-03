<script setup lang="ts">
import { RouterView } from 'vue-router'
import PrivacyShield from '@/components/PrivacyShield.vue'
</script>

<template>
  <RouterView />
  <!-- One shield and hotkey listener for all routes, including standalone classrooms. -->
  <PrivacyShield />
</template>
