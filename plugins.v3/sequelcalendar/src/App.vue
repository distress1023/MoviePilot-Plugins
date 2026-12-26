<template>
  <Page :api="mockApi" />
</template>

<script setup>
import Page from './components/Page.vue'
const mockApi = {
  get: async () => ({ success: true, data: {} }),
  post: async () => ({ success: true }),
}
</script>
