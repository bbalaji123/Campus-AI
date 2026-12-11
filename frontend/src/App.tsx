import React from 'react'
import { BrowserRouter as Router, Routes, Route, Navigate, Outlet } from 'react-router-dom'
import Layout from './components/Layout'
import Login from './pages/Login'
import Register from './pages/Register'
import ChatInterface from './pages/ChatInterface'
import StudentQuestions from './pages/StudentQuestions'
import AdminChatbotQuestions from './pages/admin/AdminChatbotQuestions'

const getStoredUser = () => {
  try {
    const rawUser = localStorage.getItem('user')
    return rawUser ? JSON.parse(rawUser) : null
  } catch {
    return null
  }
}

const isAuthenticated = () => Boolean(localStorage.getItem('token'))
const getRole = () => getStoredUser()?.role

const getHomePath = () => (getRole() === 'admin' ? '/admin/chatbot-questions' : '/chat')

const RequireAuth: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  if (!isAuthenticated()) {
    return <Navigate to="/login" replace />
  }

  return <>{children}</>
}

const PublicOnly: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  if (isAuthenticated()) {
    return <Navigate to={getHomePath()} replace />
  }

  return <>{children}</>
}

const ProtectedLayout: React.FC = () => (
  <RequireAuth>
    <Layout>
      <Outlet />
    </Layout>
  </RequireAuth>
)

const RequireRole: React.FC<{ role: 'admin' | 'student' }> = ({ role }) => {
  const currentRole = getRole()
  if (currentRole !== role) {
    return <Navigate to={getHomePath()} replace />
  }

  return <Outlet />
}

function App() {
  return (
    <Router future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route
          path="/login"
          element={
            <PublicOnly>
              <Login />
            </PublicOnly>
          }
        />
        <Route
          path="/register"
          element={
            <PublicOnly>
              <Register />
            </PublicOnly>
          }
        />
        <Route element={<ProtectedLayout />}>
          <Route element={<RequireRole role="admin" />}>
            <Route path="/admin" element={<Navigate to="/admin/chatbot-questions" replace />} />
            <Route path="/admin/chatbot-questions" element={<AdminChatbotQuestions />} />
          </Route>
          <Route element={<RequireRole role="student" />}>
            <Route path="/chat" element={<ChatInterface />} />
            <Route path="/my-questions" element={<StudentQuestions />} />
          </Route>
        </Route>
        <Route path="/" element={<Navigate to={getHomePath()} replace />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    </Router>
  )
}

export default App
