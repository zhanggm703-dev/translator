<!-- Organization: zhanggaoming -->
<template>
  <el-container class="app-container">
    <!-- ==================== 侧边栏 ==================== -->
    <el-aside :width="sidebarCollapsed ? '64px' : '220px'" class="app-aside">
      <!-- Logo 区域 -->
      <div class="sidebar-logo" @click="$router.push('/admin/users')">
        <el-icon :size="24" color="#60a5fa"><Cpu /></el-icon>
        <span v-show="!sidebarCollapsed" class="logo-text">管理后台</span>
      </div>

      <!-- 二级导航菜单 -->
      <el-menu
        router
        :default-active="activeMenu"
        :collapse="sidebarCollapsed"
        :collapse-transition="false"
        class="sidebar-menu"
      >
        <!-- 仪表盘 -->
        <el-menu-item index="/admin/dashboard">
          <el-icon><Odometer /></el-icon>
          <template #title>监控仪表盘</template>
        </el-menu-item>

        <!-- 翻译平台 -->
        <el-sub-menu index="translate-group">
          <template #title>
            <el-icon><Compass /></el-icon>
            <span>翻译平台</span>
          </template>
          <el-menu-item index="/admin/translate/text">
            <el-icon><Document /></el-icon>
            <template #title>文本翻译</template>
          </el-menu-item>
          <el-menu-item index="/admin/translate/document">
            <el-icon><Files /></el-icon>
            <template #title>文档翻译</template>
          </el-menu-item>
          <el-menu-item index="/admin/translate/memory">
            <el-icon><Collection /></el-icon>
            <template #title>翻译记忆库</template>
          </el-menu-item>
        </el-sub-menu>

        <!-- 用户管理 -->
        <el-menu-item index="/admin/users">
          <el-icon><Avatar /></el-icon>
          <template #title>用户管理</template>
        </el-menu-item>

        <!-- 术语管理 -->
        <el-menu-item index="/admin/terms">
          <el-icon><Notebook /></el-icon>
          <template #title>术语管理</template>
        </el-menu-item>

        <!-- 操作日志 -->
        <el-menu-item index="/admin/logs">
          <el-icon><List /></el-icon>
          <template #title>操作日志</template>
        </el-menu-item>

        <!-- 设置 -->
        <el-menu-item index="/admin/settings">
          <el-icon><Setting /></el-icon>
          <template #title>设置</template>
        </el-menu-item>

        <!-- 用户信息 -->
        <el-menu-item index="/admin/profile">
          <el-icon><UserFilled /></el-icon>
          <template #title>用户信息</template>
        </el-menu-item>
      </el-menu>

      <!-- 底部用户区 -->
      <div class="sidebar-footer" v-show="!sidebarCollapsed">
        <div class="user-info">
          <el-avatar :size="32" icon="UserFilled" style="background-color: #f56c6c;" />
          <span class="username">{{ username }}</span>
          <el-tag size="small" type="danger">管理员</el-tag>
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
            <el-breadcrumb-item :to="{ path: '/admin/dashboard' }">首页</el-breadcrumb-item>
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
          <keep-alive>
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
  Compass,
  Fold,
  Expand,
  UserFilled,
  SwitchButton,
  Avatar,
  Collection,
  Notebook,
  Odometer,
  Monitor,
  List,
  Setting,
} from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { logout } from '@/api/auth'
import pkg from '../../../package.json'

export default {
  name: 'AdminLayout',
  components: {
    Document,
    Files,
    Compass,
    Fold,
    Expand,
    UserFilled,
    SwitchButton,
    Avatar,
    Collection,
    Notebook,
    Odometer,
    Monitor,
    List,
    Setting,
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
      return this.$route.path
    },
    currentTitle() {
      return this.$route.meta?.title || '管理后台'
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
      } catch (e) { console.error(e);
        return {}
      }
    },
    async handleLogout() {
      try {
        await logout()
      } catch (e) { console.error(e);
        // ignore
      }
      sessionStorage.removeItem('token')
      sessionStorage.removeItem('user')
      ElMessage.success('已退出登录')
      this.$router.push('/login')
    },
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

.app-aside :deep(.el-sub-menu__title) {
  color: rgba(255, 255, 255, 0.65);
  height: 44px;
  line-height: 44px;
  margin: 3px 0;
  border-radius: 6px;
}

.app-aside :deep(.el-sub-menu__title:hover) {
  background-color: rgba(255, 255, 255, 0.08);
  color: #fff;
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

.header-breadcrumb {
  margin-left: 16px;
}
.header-breadcrumb :deep(.el-breadcrumb__inner) {
  color: var(--text-secondary);
  font-weight: 400;
}
.header-breadcrumb :deep(.el-breadcrumb__inner.is-link:hover) {
  color: var(--color-primary);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.header-version {
  font-size: 12px;
  color: var(--text-muted);
  font-weight: 500;
  background: #f1f5f9;
  padding: 2px 10px;
  border-radius: 10px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.collapse-btn {
  cursor: pointer;
  color: #606266;
  transition: color 0.2s;
}

.collapse-btn:hover {
  color: #409eff;
}

.admin-badge {
  font-weight: 600;
}

.page-title {
  font-size: 16px;
  font-weight: 500;
  color: #303133;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.app-main {
  background: var(--bg-page);
  overflow-y: auto;
  padding: 32px 40px 48px;
}

.page-header {
  margin-bottom: 16px;
}
.page-header .page-title {
  font-size: 22px;
  font-weight: 700;
  color: var(--text-primary);
  margin: 0;
  letter-spacing: .2px;
}
</style>


<style>
.monitor-page .el-row { display: flex; flex-wrap: wrap }
.monitor-page .el-row > .el-col { display: flex }
.monitor-page .el-row > .el-col > * { flex: 1 }
.monitor-page .mc,
.monitor-page .metric-card { min-height: 100px; overflow: hidden }
</style>
