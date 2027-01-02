import { Button, List, ListItem, ListItemIcon, ListItemText } from '@mui/material';
import {
  Warning as WarningIcon, Info as InfoIcon, CheckCircle as CheckCircleIcon,
  Lightbulb as LightbulbIcon, EmojiEvents as AchievementIcon,
} from '@mui/icons-material';
import { useAppContext } from '../../context/dashboardContext';
import RecordList from '../../workspace/RecordList';

export default function NotificationCenter() {
  const { notifications, unreadNotifications, markNotificationsAsRead } = useAppContext();
  // Get icon based on notification type
  const getNotificationIcon = (type) => {
    switch (type) {
      case 'budget_warning':
      case 'budget_exceeded':
      case 'budget_alert':
        return <WarningIcon color="error" />;
      case 'goal_progress':
      case 'goal_created':
        return <InfoIcon color="info" />;
      case 'goal_completed':
        return <CheckCircleIcon color="success" />;
      case 'achievement':
        return <AchievementIcon color="secondary" />;
      case 'budget_created':
        return <InfoIcon color="primary" />;
      default:
        return <LightbulbIcon color="primary" />;
    }
  };


  return <>
    <header className="ledger-heading">
      <div><h1>Notifications</h1><p>{unreadNotifications} unread across all pages</p></div>
      <Button disabled={!unreadNotifications} onClick={() => markNotificationsAsRead()}>Mark all as read</Button>
    </header>
    <section className="ledger-panel">
      {!notifications.length && <p>No notifications yet.</p>}
      <RecordList label="notifications" rows={notifications}
        text={n => [n.message, n.type.replaceAll('_', ' ')]} group={n => n.read ? 'Read' : 'Unread'} filterLabel="Read status" date={n => n.created_at}>
        {page => <List>{page.map(n => <ListItem divider key={n.id} sx={{ flexWrap: 'wrap', gap: 1 }}>
          <ListItemIcon>{getNotificationIcon(n.type)}</ListItemIcon>
          <ListItemText primary={n.message} primaryTypographyProps={{ fontWeight: n.read ? 400 : 700 }}
            secondary={new Date(n.created_at).toLocaleString()} sx={{ flex: '1 1 200px', overflowWrap: 'anywhere' }} />
          {!n.read && <Button size="small" onClick={() => markNotificationsAsRead([n.id])}>Mark read</Button>}
        </ListItem>)}</List>}
      </RecordList>
    </section>
  </>;
}
