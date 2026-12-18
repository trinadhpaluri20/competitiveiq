import { AlertCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { Button, EmptyState } from "../components/ui";

export function NotFoundPage() {
  return (
    <EmptyState
      icon={AlertCircle}
      title="Page not found"
      description="The requested CompetitorIQ view does not exist."
      action={
        <Link to="/">
          <Button variant="primary">Return to Dashboard</Button>
        </Link>
      }
    />
  );
}
