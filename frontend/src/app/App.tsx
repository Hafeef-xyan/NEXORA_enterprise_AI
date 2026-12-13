import { KitPage } from "@/features/kit/KitPage";
import { ThemeProvider, ToastProvider } from "@/ui";

export function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <KitPage />
      </ToastProvider>
    </ThemeProvider>
  );
}
