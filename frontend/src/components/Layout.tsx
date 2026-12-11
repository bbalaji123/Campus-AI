import React, { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink, useLocation, useNavigate } from 'react-router-dom'
import AutoAwesomeRoundedIcon from '@mui/icons-material/AutoAwesomeRounded'
import SmartToyRoundedIcon from '@mui/icons-material/SmartToyRounded'
import ContactSupportRoundedIcon from '@mui/icons-material/ContactSupportRounded'
import MenuRoundedIcon from '@mui/icons-material/MenuRounded'
import LogoutRoundedIcon from '@mui/icons-material/LogoutRounded'
import LoginRoundedIcon from '@mui/icons-material/LoginRounded'
import DarkModeRoundedIcon from '@mui/icons-material/DarkModeRounded'
import LightModeRoundedIcon from '@mui/icons-material/LightModeRounded'
import {
  AppBar,
  Avatar,
  Box,
  Divider,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Paper,
  Stack,
  Toolbar,
  Tooltip,
  Typography,
  Button,
} from '@mui/material'
import { ThemeModeContext } from '../ThemeModeContext'

interface LayoutProps {
  children: React.ReactNode
}

interface NavItem {
  name: string
  href: string
  icon: React.ElementType
}

const drawerWidth = 290

const STUDENT_NAVIGATION: NavItem[] = [
  { name: 'AI Chatbot', href: '/chat', icon: SmartToyRoundedIcon },
  { name: 'My Questions', href: '/my-questions', icon: ContactSupportRoundedIcon },
]

const ADMIN_NAVIGATION: NavItem[] = [
  { name: 'Chatbot Questions', href: '/admin/chatbot-questions', icon: ContactSupportRoundedIcon },
]

const Layout: React.FC<LayoutProps> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [user, setUser] = useState<any>(null)
  const location = useLocation()
  const navigate = useNavigate()
  const { mode, toggleMode } = React.useContext(ThemeModeContext)

  useEffect(() => {
    const token = localStorage.getItem('token')
    const userData = localStorage.getItem('user')

    if (token && userData) {
      setUser(JSON.parse(userData))
    }
  }, [])

  const handleLogout = () => {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    setUser(null)
    navigate('/login')
  }

  const navigation = useMemo(
    () => (user?.role === 'admin' ? ADMIN_NAVIGATION : STUDENT_NAVIGATION),
    [user?.role]
  )

  const isActive = (path: string) => location.pathname === path || location.pathname.startsWith(`${path}/`)

  const drawerContent = (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Stack direction="row" alignItems="center" spacing={1.25} sx={{ px: 2, py: 2 }}>
        <Avatar sx={{ bgcolor: 'primary.main' }}>
          <AutoAwesomeRoundedIcon />
        </Avatar>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 800, lineHeight: 1.2 }} noWrap>
            AI Student Support
          </Typography>
          <Typography variant="caption" color="text.secondary">
          
          </Typography>
        </Box>
      </Stack>
      <Divider />

      <List sx={{ px: 1.2, py: 1.5, flex: 1, overflowY: 'auto' }}>
        {navigation.map((item) => {
          const Icon = item.icon
          const active = isActive(item.href)
          return (
            <ListItemButton
              key={item.name}
              component={RouterLink}
              to={item.href}
              onClick={() => setMobileOpen(false)}
              sx={{
                borderRadius: 2,
                mb: 0.5,
                bgcolor: active ? 'primary.main' : 'transparent',
                color: active ? '#fff' : 'text.primary',
                '&:hover': {
                  bgcolor: active ? 'primary.dark' : 'action.hover',
                },
              }}
            >
              <ListItemIcon sx={{ color: 'inherit', minWidth: 36 }}>
                <Icon fontSize="small" />
              </ListItemIcon>
              <ListItemText primary={item.name} primaryTypographyProps={{ fontSize: 14, fontWeight: 700 }} />
            </ListItemButton>
          )
        })}
      </List>
    </Box>
  )

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <AppBar
        position="fixed"
        color="inherit"
        elevation={0}
        sx={{
          width: { lg: `calc(100% - ${drawerWidth}px)` },
          ml: { lg: `${drawerWidth}px` },
          borderBottom: '1px solid',
          borderColor: 'divider',
          backdropFilter: 'blur(6px)',
        }}
      >
        <Toolbar sx={{ minHeight: 72, px: { xs: 1.5, sm: 2.5 } }}>
          <IconButton
            edge="start"
            color="inherit"
            onClick={() => setMobileOpen(true)}
            sx={{ display: { lg: 'none' }, mr: 1 }}
          >
            <MenuRoundedIcon />
          </IconButton>

          <Typography variant="h6" sx={{ fontWeight: 700, flex: 1 }}>
            {navigation.find((item) => isActive(item.href))?.name || 'AI Student Support System'}
          </Typography>

          <Tooltip title={mode === 'light' ? 'Enable dark theme' : 'Enable light theme'}>
            <IconButton color="inherit" onClick={toggleMode}>
              {mode === 'light' ? <DarkModeRoundedIcon /> : <LightModeRoundedIcon />}
            </IconButton>
          </Tooltip>

          {user ? (
            <Stack direction="row" alignItems="center" spacing={1.25} sx={{ ml: 1.5 }}>
              <Paper
                variant="outlined"
                sx={{
                  px: 1.4,
                  py: 0.8,
                  borderRadius: 99,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1,
                }}
              >
                <Avatar sx={{ width: 24, height: 24, bgcolor: 'secondary.main', fontSize: 12 }}>
                  {user?.firstName?.[0] || 'U'}
                </Avatar>
                <Typography variant="body2" sx={{ fontWeight: 700 }}>
                  {user.firstName} {user.lastName}
                </Typography>
              </Paper>
              <Button
                color="error"
                variant="outlined"
                startIcon={<LogoutRoundedIcon />}
                onClick={handleLogout}
                sx={{ borderRadius: 99 }}
              >
                Logout
              </Button>
            </Stack>
          ) : (
            <Button component={RouterLink} to="/login" variant="outlined" startIcon={<LoginRoundedIcon />} sx={{ ml: 1 }}>
              Login
            </Button>
          )}
        </Toolbar>
      </AppBar>

      <Box component="nav" sx={{ width: { lg: drawerWidth }, flexShrink: { lg: 0 } }}>
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={() => setMobileOpen(false)}
          ModalProps={{ keepMounted: true }}
          sx={{
            display: { xs: 'block', lg: 'none' },
            '& .MuiDrawer-paper': { width: drawerWidth, boxSizing: 'border-box' },
          }}
        >
          {drawerContent}
        </Drawer>
        <Drawer
          variant="permanent"
          open
          sx={{
            display: { xs: 'none', lg: 'block' },
            '& .MuiDrawer-paper': {
              width: drawerWidth,
              boxSizing: 'border-box',
              borderRight: '1px solid',
              borderColor: 'divider',
              backgroundColor: 'background.paper',
            },
          }}
        >
          {drawerContent}
        </Drawer>
      </Box>

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          width: { lg: `calc(100% - ${drawerWidth}px)` },
          pt: 10.5,
          px: { xs: 1.25, sm: 2.25 },
          pb: 2.5,
        }}
      >
        <Box sx={{ maxWidth: 1300, mx: 'auto' }}>{children}</Box>
      </Box>
    </Box>
  )
}

export default Layout
