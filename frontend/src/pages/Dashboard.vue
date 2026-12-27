<script>
import { defineComponent } from "vue";
import { isLoggedIn } from "../auth-client.ts";

export default defineComponent({
    data() {
        return {
            isLoggedIn: false,
            ready: false,
        };
    },
    async mounted() {
        this.isLoggedIn = await isLoggedIn();
        this.ready = true;
    },
});
</script>

<template>
    <div class="app-shell">
        <header class="my-navbar">
            <div class="navbar-inner">
                <router-link to="/" class="brand-link" aria-label="CommonRiff home">
                    <img src="/icon.png" class="brand-icon" alt="" />
                    <span class="brand-text">CommonRiff</span>
                </router-link>

                <nav class="toolbar" v-show="ready" aria-label="Main navigation">
                    <router-link to="/" v-if="isLoggedIn" class="nav-link-item" active-class="active">
                        <font-awesome-icon :icon='["fas", "folder"]' />
                        <span>Tabs</span>
                    </router-link>

                    <router-link to="/new-tab" v-if="isLoggedIn" class="nav-link-item" active-class="active">
                        <font-awesome-icon :icon='["fas", "plus"]' />
                        <span>New Tab</span>
                    </router-link>

                    <router-link to="/settings" class="nav-link-item" active-class="active">
                        <font-awesome-icon :icon='["fas", "gear"]' />
                        <span>Settings</span>
                    </router-link>
                </nav>
            </div>
        </header>

        <router-view />
    </div>
</template>

<style lang="scss" scoped>
@import "../styles/vars.scss";

.app-shell {
    min-height: 100vh;
    display: flex;
    flex-direction: column;
}

.my-navbar {
    position: sticky;
    top: 0;
    z-index: 2000;
    width: 100%;
    height: 64px;
    flex-shrink: 0;
    background: rgba(20, 22, 27, 0.88);
    backdrop-filter: blur(16px) saturate(140%);
    -webkit-backdrop-filter: blur(16px) saturate(140%);
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.18);

    [data-bs-theme="light"] & {
        background: rgba(255, 255, 255, 0.88);
        border-bottom-color: rgba(0, 0, 0, 0.08);
    }

    .navbar-inner {
        width: 100%;
        max-width: 1120px;
        height: 100%;
        margin: 0 auto;
        padding: 0 22px;
        display: flex;
        align-items: center;
        gap: 28px;
    }

    .brand-link {
        display: inline-flex;
        align-items: center;
        gap: 10px;
        color: #f4f6fb;
        font-size: 1.05rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        text-decoration: none;
        flex-shrink: 0;

        [data-bs-theme="light"] & {
            color: #1c2024;
        }

        .brand-icon {
            width: 38px;
            height: 38px;
            border-radius: 10px;
            object-fit: cover;
            box-shadow: 0 4px 14px rgba(49, 49, 198, 0.4);
        }

        &:hover {
            color: #fff;

            [data-bs-theme="light"] & {
                color: #000;
            }
        }
    }

    .toolbar {
        display: flex;
        align-items: center;
        gap: 4px;

        .nav-link-item {
            display: inline-flex;
            flex-direction: row;
            align-items: center;
            gap: 8px;
            padding: 8px 12px;
            border-radius: 8px;
            color: rgba(226, 232, 240, 0.72);
            font-size: 0.88rem;
            font-weight: 500;
            line-height: 1;
            white-space: nowrap;
            text-decoration: none;
            transition: background-color 0.15s, color 0.15s;

            [data-bs-theme="light"] & {
                color: #4a5560;
            }

            svg {
                font-size: 14px;
                width: 14px;
            }

            &:hover {
                background: rgba(255, 255, 255, 0.07);
                color: #fff;

                [data-bs-theme="light"] & {
                    background: rgba(0, 0, 0, 0.06);
                    color: #111;
                }
            }

            &.active {
                background: rgba(99, 102, 241, 0.2);
                color: #c7d2fe;

                [data-bs-theme="light"] & {
                    background: rgba(49, 49, 198, 0.1);
                    color: #3131c6;
                }
            }
        }
    }
}

.mobile {
    .my-navbar {
        height: 56px;

        .navbar-inner {
            padding: 0 12px;
            gap: 10px;
        }

        .brand-link {
            gap: 8px;
            font-size: 0.95rem;

            .brand-icon {
                width: 32px;
                height: 32px;
                border-radius: 8px;
            }
        }

        .toolbar {
            gap: 2px;

            .nav-link-item {
                padding: 8px;
                gap: 5px;
                font-size: 0.78rem;

                svg {
                    font-size: 12px;
                    width: 12px;
                }
            }
        }
    }
}

@media (max-width: 420px) {
    .mobile .my-navbar {
        .brand-text {
            display: none;
        }

        .toolbar .nav-link-item span {
            display: none;
        }
    }
}
</style>
