import { SymbolView } from 'expo-symbols';
import { Tabs } from 'expo-router';
import { Platform } from 'react-native';

import Colors from '@/constants/Colors';
import { useColorScheme } from '@/components/useColorScheme';
import { useClientOnlyValue } from '@/components/useClientOnlyValue';

const icon = (ios: string, android: string) =>
  function TabIcon({ color }: { color: string | null | undefined }) {
    return (
      <SymbolView
        name={{ ios: ios as any, android: android as any, web: android as any }}
        tintColor={color ?? undefined}
        size={24}
      />
    );
  };

export default function TabLayout() {
  const colorScheme = useColorScheme() ?? 'light';

  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: Colors[colorScheme].tint,
        tabBarInactiveTintColor: Colors[colorScheme].tabIconDefault,
        tabBarStyle: {
          backgroundColor: Colors[colorScheme].card,
          borderTopColor: Colors[colorScheme].border,
          height: Platform.OS === 'ios' ? 88 : 64,
          paddingTop: 6,
        },
        headerStyle: { backgroundColor: Colors[colorScheme].background },
        headerTintColor: Colors[colorScheme].text,
        headerShadowVisible: false,
        headerShown: useClientOnlyValue(false, true),
      }}>
      <Tabs.Screen
        name="index"
        options={{
          title: 'Home',
          tabBarLabel: 'Home',
          tabBarIcon: icon('house.fill', 'home'),
        }}
      />
      <Tabs.Screen
        name="assets"
        options={{
          title: 'Assets',
          tabBarIcon: icon('chart.pie.fill', 'pie_chart'),
        }}
      />
      <Tabs.Screen
        name="reports"
        options={{
          title: 'Reports',
          tabBarIcon: icon('chart.bar.fill', 'bar_chart'),
        }}
      />
      <Tabs.Screen
        name="budget"
        options={{
          title: 'Budget',
          tabBarIcon: icon('target', 'track_changes'),
        }}
      />
      <Tabs.Screen
        name="dues"
        options={{
          title: 'Due',
          tabBarIcon: icon('calendar', 'event'),
        }}
      />
    </Tabs>
  );
}
