import { useLogout } from "./queries";

type LogoutButtonProps = {
  className: string;
};

export function LogoutButton({ className }: LogoutButtonProps) {
  const logout = useLogout();

  return (
    <button
      type="button"
      className={className}
      disabled={logout.isPending}
      onClick={() => logout.mutate()}
    >
      Log out
    </button>
  );
}
