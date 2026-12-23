<!-- Organization: zhanggaoming -->
<template>
  <el-container class="app-container">
    <!-- ==================== 侧边栏 ==================== -->
    <el-aside :width="sidebarCollapsed ? '64px' : '220px'" class="app-aside">
      <!-- Logo 区域 -->
      <div class="sidebar-logo" @click="$router.push('/user/text')">
        <el-icon :size="24" color="#60a5fa"><Compass /></el-icon>
        <span v-show="!sidebarCollapsed" class="logo-text">翻译平台</span>
      </div>

      <!-- 导航菜单 -->
      <el-menu
        router
        :default-active="activeMenu"
        :collapse="sidebarCollapsed"
        :collapse-transition="false"
        class="sidebar-menu"
      >
        <el-menu-item index="/user/text">
          <el-icon><Document /></el-icon>
          <template #title>文本翻译</template>
        </el-menu-item>
        <el-menu-item index="/user/document">
          <el-icon><Files /></el-icon>
          <template #title>文档翻译</template>
        </el-menu-item>
        <el-menu-item index="/user/memory">
          <el-icon><Collection /></el-icon>
          <template #title>翻译记忆库</template>
        </el-menu-item>
        <el-menu-item index="/user/terms">
          <el-icon><Notebook /></el-icon>
          <template #title>术语库</template>
        </el-menu-item>
        <el-menu-item index="/user/profile">
          <el-icon><UserFilled /></el-icon>
          <template #title>个人信息</template>
        </el-menu-item>
      </el-menu>

      <!-- 底部用户区 -->
      <div class="sidebar-footer" v-show="!sidebarCollapsed">
        <div class="user-info">
          <el-avatar :size="32" icon="UserFilled" />
          <span class="username">{{ username }}</span>
          <el-tag size="small" type="info">用户</el-tag>
        </div>
        <el-button text size="small" @click="handleLogout" class="logout-btn">
          <el-icon><SwitchButton /></el-icon> 退出登录
        </el-button>
      </div>
    </el-aside>

    <!-- ==================== 主体 ==================== -->
    <el-container>
      <!-- 顶部栏 -->
      <el-header class="app-header">
        <div class="header-left">
          <el-icon
            class="collapse-btn"
            :size="20"
            @click="sidebarCollapsed = !sidebarCollapsed"
          >
            <Fold v-if="!sidebarCollapsed" />
            <Expand v-else />
          </el-icon>
          <el-breadcrumb separator="/" class="header-breadcrumb">
            <el-breadcrumb-item :to="{ path: '/user/text' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item>{{ currentTitle }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <span class="header-version">v{{ appVersion }}</span>
        </div>
      </el-header>

      <!-- 内容区 -->
      <el-main class="app-main">
        <div class="page-header">
          <h2 class="page-title">{{ currentTitle }}</h2>
        </div>
        <router-view v-slot="{ Component }">
          <keep-alive :include="cachedViews">
            <component :is="Component" />
          </keep-alive>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script>
import {
  Document,
  Files,
  Collection,
  Notebook,
  Compass,
  Fold,
  Expand,
  UserFilled,
  SwitchButton,
} from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { logout } from '@/api/auth'
import pkg from '../../../package.json'

export default {
  name: 'UserLayout',
  components: {
    Document,
    Files,
    Collection,
    Notebook,
    Compass,
    Fold,
    Expand,
    UserFilled,
    SwitchButton,
  },
  data() {
    return {
      sidebarCollapsed: false,
      username: '',
      appVersion: pkg.version,
    }
  },
  computed: {
    activeMenu() {
      const validPaths = [
        '/user/text',
        '/user/document',
        '/user/memory',
        '/user/terms',
        '/user/profile',
      ]
      return validPaths.includes(this.$route.path) ? this.$route.path : '/user/text'
    },
    currentTitle() {
      return this.$route.meta?.title || '翻译平台'
    },
    cachedViews() {
      return ['TextTranslate', 'Memory', 'Terms']
    },
  },
  created() {
    const user = this.getUser()
    this.username = user?.username || ''
  },
  methods: {
    getUser() {
      try {
        return JSON.parse(sessionStorage.getItem('user') || '{}')
      } catch {
        return {}
      }
    },
    async handleLogout() {
      try {
        await logout()
      } catch {
        // ignore
      }
      sessionStorage.removeItem('token')
      sessionStorage.removeItem('user')
      ElMessage.success('已退出登录')
      this.$router.push('/login')
    },
    clearCache(viewName) {
      const index = this.cachedViews.indexOf(viewName)
      if (index > -1) {
        this.cachedViews.splice(index, 1)
        setTimeout(() => {
          this.cachedViews.push(viewName)
        }, 0)
      }
    },
  },
  provide() {
    return {
      clearCache: this.clearCache,
    }
  },
}
</script>

<style scoped>
.app-container {
  height: 100vh;
}

.app-aside {
  background: linear-gradient(180deg, #102542 0%, #0d1b31 100%);
  border-right: 1px solid rgba(255,255,255,.06);
  transition: width 0.3s ease;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.sidebar-logo {
  height: 64px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  cursor: pointer;
  border-bottom: 1px solid rgba(255, 255, 255, 0.10);
}

.logo-text {
  color: #fff;
  font-size: 16px;
  font-weight: 600;
  white-space: nowrap;
}

.sidebar-menu {
  flex: 1;
  border-right: none;
  background-color: transparent;
  padding: 12px 10px;
}

.sidebar-footer {
  padding: 12px 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.username {
  color: rgba(255, 255, 255, 0.85);
  font-size: 13px;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.logout-btn {
  width: 100%;
  justify-content: flex-start;
  color: rgba(255, 255, 255, 0.45);
}

.logout-btn:hover {
  color: #f56c6c;
}

/* ==================== Element Plus 暗色覆盖 ==================== */
.app-aside :deep(.el-menu) {
  background-color: transparent;
  border-right: none;
}

.app-aside :deep(.el-menu-item) {
  color: rgba(255, 255, 255, 0.65);
  height: 44px;
  line-height: 44px;
  margin: 3px 0;
  border-radius: 6px;
}

.app-aside :deep(.el-menu-item:hover) {
  background-color: rgba(255, 255, 255, 0.08);
  color: #fff;
}

.app-aside :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, #2563eb, #1d4ed8);
  color: #fff;
  box-shadow: 0 4px 10px rgba(37,99,235,.22);
}

/* ==================== 顶部栏 ==================== */
.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--border-color);
  background: #fff;
  padding: 0 28px;
  height: 64px;
  box-shadow: 0 1px 0 rgba(15,31,54,.04);
}

.collapse-btn {
  cursor: pointer;
  color: var(--text-secondary);
  transition: color .2s;
}
.collapse-btn:hover { color: var(--color-primary); }

.header-breadcrumb { margin-left: 16px; }
.header-breadcrumb :deep(.el-breadcrumb__inner) { color: var(--text-secondary); font-weight: 400; }
.header-breadcrumb :deep(.el-breadcrumb__inner.is-link:hover) { color: var(--color-primary); }

.header-right { display: flex; align-items: center; gap: 12px; }
.header-version {
  font-size: 12px; color: var(--text-muted); font-weight: 500;
  background: #f1f5f9; padding: 2px 10px; border-radius: 10px;
}

.app-main {
  background: var(--bg-page);
  overflow-y: auto;
  padding: 32px 40px 48px;
}

.page-header { margin-bottom: 16px; }
.page-header .page-title {
  font-size: 22px;
  font-weight: 700;
  color: var(--text-primary);
  margin: 0;
  letter-spacing: .2px;
}
</style>
